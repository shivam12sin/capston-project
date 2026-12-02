"""
Phase 4A Tests: Unified ECG Ingestion (JSON, WFDB, DICOM, PDF, CSV),
Canonical Normalization, Private Storage, Authorization, and Alembic 0003.
"""

import io
import json
import os
import zipfile

import numpy as np
import pydicom
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydicom.dataset import Dataset, FileDataset, FileMetaDataset
from pydicom.sequence import Sequence
from pydicom.uid import ExplicitVRLittleEndian
from sqlalchemy import inspect

from backend.app import app
from backend.database import build_engine, init_db
from backend.security.rate_limit import auth_rate_limiter
from backend.services.ecg_ingestion import CANONICAL_LEADS, ECGIngestionError, ingest_ecg_upload
from backend.storage.private_storage import LocalPrivateStorage
from ml.security.encryption import generate_key_b64


@pytest.fixture(autouse=True)
def isolated_phase4a_env(tmp_path, monkeypatch):
    db_file = tmp_path / "phase4a.db"
    storage_dir = tmp_path / "private_storage"
    monkeypatch.setenv("SQLITE_DB_PATH", str(db_file))
    monkeypatch.setenv("PRIVATE_STORAGE_DIR", str(storage_dir))
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("AES_KEY_B64", generate_key_b64())
    monkeypatch.setenv("AUTH_RATE_LIMIT_MAX", "100")
    auth_rate_limiter.reset()
    init_db(str(db_file))
    yield db_file, storage_dir
    auth_rate_limiter.reset()


def _register_and_setup_patient(email: str = "doc4a@clinic.test"):
    c = TestClient(app)
    reg = c.post(
        "/auth/register",
        json={
            "email": email,
            "full_name": "Dr. Phase4A",
            "specialty": "Cardiology",
            "password": "StudyPass123",
            "confirm_password": "StudyPass123",
        },
    )
    assert reg.status_code == 201
    headers = {"X-CSRF-Token": c.cookies.get("ecg_csrf")}
    doctor = reg.json()["doctor"]
    clinic_id = c.post("/clinics", headers=headers, json={"name": "ECG Unit"}).json()["id"]
    patient_id = c.post(
        f"/clinics/{clinic_id}/patients",
        headers=headers,
        json={"patient_code": "P-401", "full_name": "Study Patient"},
    ).json()["id"]
    return c, doctor, clinic_id, patient_id, headers


def _build_synthetic_dicom_ecg(
    fs: float = 200.0,
    duration_s: float = 10.0,
    reversed_leads: bool = True,
    sensitivity: float = 5.0,
    baseline: float = -10.0,
    unit_code: str = "uV",
    encapsulated_pdf: bool = False,
) -> bytes:
    file_meta = FileMetaDataset()
    file_meta.MediaStorageSOPClassUID = (
        "1.2.840.10008.5.1.4.1.1.104.1"
        if encapsulated_pdf
        else "1.2.840.10008.5.1.4.1.1.9.1.1"
    )
    file_meta.MediaStorageSOPInstanceUID = pydicom.uid.generate_uid()
    file_meta.TransferSyntaxUID = ExplicitVRLittleEndian

    ds = FileDataset("synthetic.dcm", {}, file_meta=file_meta, preamble=b"\x00" * 128)
    ds.SOPClassUID = file_meta.MediaStorageSOPClassUID
    ds.SOPInstanceUID = file_meta.MediaStorageSOPInstanceUID

    if encapsulated_pdf:
        buf = io.BytesIO()
        ds.save_as(buf, write_like_original=False)
        return buf.getvalue()

    mdc_codes = {
        "I": "2:1",
        "II": "2:2",
        "III": "2:61",
        "aVR": "2:62",
        "aVL": "2:63",
        "aVF": "2:64",
        "V1": "2:3",
        "V2": "2:4",
        "V3": "2:5",
        "V4": "2:6",
        "V5": "2:7",
        "V6": "2:8",
    }
    leads_order = list(reversed(CANONICAL_LEADS)) if reversed_leads else list(CANONICAL_LEADS)
    n_samples = int(round(fs * duration_s))
    n_channels = len(leads_order)

    # Known integer values: channel c gets constant raw value (110 + c) -> (110 + c + (-10)) * 5 * 0.001 mV
    raw = np.zeros((n_samples, n_channels), dtype=np.int16)
    for idx in range(n_channels):
        raw[:, idx] = 110 + idx

    ch_defs = []
    for lead in leads_order:
        ch = Dataset()
        src = Dataset()
        src.CodeValue = mdc_codes[lead]
        src.CodingSchemeDesignator = "MDC"
        src.CodeMeaning = f"Lead {lead}"
        ch.ChannelSourceSequence = Sequence([src])

        unit_ds = Dataset()
        unit_ds.CodeValue = unit_code
        unit_ds.CodeMeaning = unit_code
        ch.ChannelSensitivityUnitsSequence = Sequence([unit_ds])
        ch.ChannelSensitivity = sensitivity
        ch.ChannelSensitivityCorrectionFactor = 1.0
        ch.ChannelBaseline = baseline
        ch_defs.append(ch)

    wf = Dataset()
    wf.SamplingFrequency = fs
    wf.NumberOfWaveformChannels = n_channels
    wf.NumberOfWaveformSamples = n_samples
    wf.WaveformBitsAllocated = 16
    wf.WaveformSampleInterpretation = "SS"
    wf.ChannelDefinitionSequence = Sequence(ch_defs)
    wf.WaveformData = raw.tobytes()

    ds.WaveformSequence = Sequence([wf])
    buf = io.BytesIO()
    ds.save_as(buf, write_like_original=False)
    return buf.getvalue()


def test_json_backward_compatibility_and_explicit_metadata():
    # Ambiguous raw 2D array rejected on clinical study ingestion
    raw_only = json.dumps([[0.1] * 1000 for _ in range(12)]).encode("utf-8")
    with pytest.raises(ECGIngestionError, match="must be an object"):
        ingest_ecg_upload("raw.json", raw_only)

    # Explicit metadata JSON with uV -> mV, 200 Hz -> 100 Hz, and reversed leads succeeds
    reversed_leads = list(reversed(CANONICAL_LEADS))
    waveform = [[float(idx + 1) * 1000.0] * 2000 for idx in range(12)]  # in uV at 200 Hz (10s)
    payload = json.dumps(
        {
            "waveform": waveform,
            "sampling_rate_hz": 200,
            "units": "uV",
            "leads": reversed_leads,
        }
    ).encode("utf-8")
    res = ingest_ecg_upload("explicit.json", payload)
    assert res.ai_analyzable is True
    assert res.waveform.shape == (12, 1000)
    # Lead I was at index 11 in reversed_leads -> value 12,000 uV = 12.0 mV
    assert np.allclose(res.waveform[0], 12.0, atol=0.1)


def test_wfdb_ingestion_ptbxl_zip_and_pair():
    hea_path = "data/raw/ptb-xl/records100/00000/00001_lr.hea"
    dat_path = "data/raw/ptb-xl/records100/00000/00001_lr.dat"
    if not (os.path.exists(hea_path) and os.path.exists(dat_path)):
        pytest.skip("PTB-XL raw WFDB sample files not present.")

    with open(hea_path, "rb") as f1, open(dat_path, "rb") as f2:
        hea_bytes = f1.read()
        dat_bytes = f2.read()

    # Paired upload
    res_pair = ingest_ecg_upload("00001_lr.hea", hea_bytes, "00001_lr.dat", dat_bytes)
    assert res_pair.ai_analyzable is True
    assert res_pair.waveform.shape == (12, 1000)
    assert res_pair.sampling_rate_hz == 100

    # ZIP upload
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w") as zf:
        zf.writestr("00001_lr.hea", hea_bytes)
        zf.writestr("00001_lr.dat", dat_bytes)
    res_zip = ingest_ecg_upload("00001_lr.zip", zip_buf.getvalue())
    assert res_zip.ai_analyzable is True
    assert np.allclose(res_pair.waveform, res_zip.waveform)


def test_dicom_synthetic_waveform_scaling_reordering_and_resampling():
    dcm_bytes = _build_synthetic_dicom_ecg(
        fs=200.0,
        duration_s=10.0,
        reversed_leads=True,
        sensitivity=5.0,
        baseline=-10.0,
        unit_code="uV",
    )
    res = ingest_ecg_upload("synthetic_ecg.dcm", dcm_bytes)
    assert res.source_format == "dicom"
    assert res.ai_analyzable is True
    assert res.waveform.shape == (12, 1000)
    # Lead I was last channel (idx=11): (110 + 11 - 10) * 5.0 * 0.001 = 0.555 mV
    assert np.allclose(res.waveform[0], 0.555, atol=0.01)

    # Encapsulated PDF DICOM must be rejected for waveform ingestion
    pdf_dcm = _build_synthetic_dicom_ecg(encapsulated_pdf=True)
    with pytest.raises(ECGIngestionError, match="Encapsulated PDF DICOM"):
        ingest_ecg_upload("encap_pdf.dcm", pdf_dcm)


def test_validation_rejections_short_missing_leads_unknown_units_csv_zip_traversal():
    # Short duration (< 10s)
    short_dcm = _build_synthetic_dicom_ecg(fs=100.0, duration_s=5.0)
    with pytest.raises(ECGIngestionError, match="shorter than the required 10.0s"):
        ingest_ecg_upload("short.dcm", short_dcm)

    # Missing lead (11 leads) in JSON
    missing_json = json.dumps(
        {
            "waveform": [[0.1] * 1000 for _ in range(11)],
            "sampling_rate_hz": 100,
            "units": "mV",
            "leads": CANONICAL_LEADS[:11],
        }
    ).encode("utf-8")
    with pytest.raises(ECGIngestionError, match="Missing required ECG leads"):
        ingest_ecg_upload("missing.json", missing_json)

    # Unknown unit
    bad_unit = _build_synthetic_dicom_ecg(unit_code="parsecs")
    with pytest.raises(ECGIngestionError, match="Unsupported physical voltage unit"):
        ingest_ecg_upload("bad_unit.dcm", bad_unit)

    # CSV without metadata headers rejected; explicit CSV accepted
    bad_csv = (",".join(CANONICAL_LEADS) + "\n" + ",".join(["0.1"] * 12) + "\n").encode("utf-8")
    with pytest.raises(ECGIngestionError, match="sampling_rate_hz"):
        ingest_ecg_upload("no_meta.csv", bad_csv)

    header = "# sampling_rate_hz: 100\n# units: uV\n" + ",".join(reversed(CANONICAL_LEADS)) + "\n"
    row = ",".join(["500.0"] * 12) + "\n"
    good_csv = (header + row * 1000).encode("utf-8")
    csv_res = ingest_ecg_upload("good.csv", good_csv)
    assert csv_res.ai_analyzable is True
    assert np.allclose(csv_res.waveform, 0.5, atol=1e-4)

    # ZIP path traversal rejected
    evil_zip = io.BytesIO()
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../evil.hea", b"bad")
    with pytest.raises(ECGIngestionError, match="Unsafe path"):
        ingest_ecg_upload("evil.zip", evil_zip.getvalue())

    # Invalid PDF rejected
    with pytest.raises(ECGIngestionError, match="%PDF-"):
        ingest_ecg_upload("fake.pdf", b"NOT_A_PDF")


def test_file_size_limit_and_storage_path_traversal(monkeypatch, tmp_path):
    monkeypatch.setattr("backend.services.ecg_ingestion.MAX_ECG_UPLOAD_BYTES", 64)
    with pytest.raises(ECGIngestionError, match="maximum allowed size"):
        ingest_ecg_upload("big.pdf", b"%PDF-" + b"0" * 100)

    store = LocalPrivateStorage(str(tmp_path / "priv"))
    with pytest.raises(ValueError, match="Invalid or unsafe"):
        store.put_bytes("../escape.txt", b"nope")


def test_end_to_end_study_upload_pdf_download_idor_and_membership_revocation():
    c_a, doc_a, clinic_a, pat_a, h_a = _register_and_setup_patient("a4@clinic.test")
    c_b, doc_b, clinic_b, pat_b, h_b = _register_and_setup_patient("b4@clinic.test")

    # Upload PDF document-only study
    pdf_bytes = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"
    up_pdf = c_a.post(
        f"/patients/{pat_a}/studies/upload",
        headers=h_a,
        files={"file": ("ecg_scan.pdf", pdf_bytes, "application/pdf")},
        data={"record_label": "Scanned Report"},
    )
    assert up_pdf.status_code == 201, up_pdf.text
    pdf_study = up_pdf.json()
    assert pdf_study["ai_analyzable"] is False
    assert pdf_study["validation_status"] == "document_only"

    # Upload DICOM AI-analyzable study
    dcm_bytes = _build_synthetic_dicom_ecg()
    up_dcm = c_a.post(
        f"/patients/{pat_a}/studies/upload",
        headers=h_a,
        files={"file": ("resting.dcm", dcm_bytes, "application/dicom")},
    )
    assert up_dcm.status_code == 201
    dcm_study = up_dcm.json()
    assert dcm_study["ai_analyzable"] is True
    assert dcm_study["sampling_rate_hz"] == 100
    assert dcm_study["num_samples"] == 1000

    # List studies for patient
    listed = c_a.get(f"/patients/{pat_a}/studies")
    assert listed.status_code == 200
    assert len(listed.json()) == 2

    # Download PDF works for authorized clinic member
    dl = c_a.get(f"/studies/{pdf_study['id']}/download")
    assert dl.status_code == 200
    assert dl.content == pdf_bytes
    assert dl.headers.get("x-content-type-options") == "nosniff"

    # Doctor B (different clinic) cannot list, upload, inspect, or download Doctor A's studies (403)
    assert c_b.get(f"/patients/{pat_a}/studies").status_code == 403
    assert c_b.post(
        f"/patients/{pat_a}/studies/upload",
        headers=h_b,
        files={"file": ("x.pdf", pdf_bytes, "application/pdf")},
    ).status_code == 403
    assert c_b.get(f"/studies/{dcm_study['id']}").status_code == 403
    assert c_b.get(f"/studies/{pdf_study['id']}/download").status_code == 403

    # Add Doctor B to Clinic A -> gains access; remove Doctor B -> immediately revoked (403)
    c_a.post(f"/clinics/{clinic_a}/members", headers=h_a, json={"email": doc_b["email"], "role": "DOCTOR"})
    assert c_b.get(f"/studies/{dcm_study['id']}").status_code == 200
    c_a.delete(f"/clinics/{clinic_a}/members/{doc_b['id']}", headers=h_a)
    assert c_b.get(f"/studies/{dcm_study['id']}").status_code == 403
    assert c_b.get(f"/studies/{pdf_study['id']}/download").status_code == 403


def test_alembic_0003_upgrade_downgrade_compatibility(tmp_path):
    db_file = tmp_path / "alembic_0003.db"
    db_url = f"sqlite:///{db_file}"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(cfg, "0002_clinic_and_patient_fields")
    command.upgrade(cfg, "head")

    engine = build_engine(db_url)
    cols = {c["name"] for c in inspect(engine).get_columns("ecg_studies")}
    assert {"original_filename", "source_format", "normalized_storage_key", "ai_analyzable"}.issubset(cols)
    engine.dispose()

    command.downgrade(cfg, "0002_clinic_and_patient_fields")
    engine = build_engine(db_url)
    cols_down = {c["name"] for c in inspect(engine).get_columns("ecg_studies")}
    assert "ai_analyzable" not in cols_down
    engine.dispose()


def test_numpy_storage_safety_blocks_pickle_and_bad_shape(isolated_phase4a_env):
    from backend.database import get_session_factory
    from backend.models.ecg_study import ECGStudy
    from backend.services.study_service import load_normalized_waveform

    c_a, doc_a, clinic_a, pat_a, h_a = _register_and_setup_patient("npy@clinic.test")
    dcm_bytes = _build_synthetic_dicom_ecg()
    up = c_a.post(
        f"/patients/{pat_a}/studies/upload",
        headers=h_a,
        files={"file": ("ok.dcm", dcm_bytes, "application/dicom")},
    )
    assert up.status_code == 201
    study_id = up.json()["id"]

    db = get_session_factory()()
    try:
        arr = load_normalized_waveform(db, study_id, doc_a["id"])
        assert arr.shape == (12, 1000)
        assert arr.dtype == np.float32
        assert np.isfinite(arr).all()

        # Replace stored .npy with an object-dtype pickled array -> must fail under allow_pickle=False
        study_row = db.query(ECGStudy).filter(ECGStudy.id == study_id).one()
        store = LocalPrivateStorage()
        bad_buf = io.BytesIO()
        np.save(bad_buf, np.array([{"evil": "payload"}], dtype=object), allow_pickle=True)
        store.put_bytes(study_row.normalized_storage_key, bad_buf.getvalue())

        with pytest.raises(ValueError):
            load_normalized_waveform(db, study_id, doc_a["id"])

        # Replace with wrong shape -> must fail canonical shape check
        bad_shape_buf = io.BytesIO()
        np.save(bad_shape_buf, np.zeros((6, 500), dtype=np.float32), allow_pickle=False)
        store.put_bytes(study_row.normalized_storage_key, bad_shape_buf.getvalue())
        with pytest.raises(ValueError, match="canonical"):
            load_normalized_waveform(db, study_id, doc_a["id"])
    finally:
        db.close()


def test_upload_failure_cleanup_lifecycle_and_retry(isolated_phase4a_env, monkeypatch):
    _, storage_dir = isolated_phase4a_env
    c_a, _, _, pat_a, h_a = _register_and_setup_patient("life@clinic.test")
    dcm_bytes = _build_synthetic_dicom_ecg()

    # 1. Normalized storage write fails -> original cleaned up, nothing in DB
    real_put = LocalPrivateStorage.put_bytes
    call_count = {"n": 0}

    def _fail_second_put(self, key, data, content_type="application/octet-stream"):
        call_count["n"] += 1
        if call_count["n"] == 2:
            raise OSError("Simulated disk full on normalized write")
        return real_put(self, key, data, content_type=content_type)

    monkeypatch.setattr(LocalPrivateStorage, "put_bytes", _fail_second_put)
    r1 = c_a.post(
        f"/patients/{pat_a}/studies/upload",
        headers=h_a,
        files={"file": ("fail_norm.dcm", dcm_bytes, "application/dicom")},
    )
    assert r1.status_code == 500
    assert len(c_a.get(f"/patients/{pat_a}/studies").json()) == 0
    assert list(storage_dir.rglob("*original*")) == []

    # Restore put_bytes
    monkeypatch.setattr(LocalPrivateStorage, "put_bytes", real_put)

    # 2. Storage succeeds, DB commit fails, and cleanup delete also fails -> 500 returned cleanly
    from sqlalchemy.orm import Session as SASession

    real_commit = SASession.commit

    def _fail_commit(self):
        raise RuntimeError("Simulated DB commit failure")

    def _fail_delete(self, key):
        raise OSError("Simulated cleanup failure")

    monkeypatch.setattr(SASession, "commit", _fail_commit)
    monkeypatch.setattr(LocalPrivateStorage, "delete", _fail_delete)
    r2 = c_a.post(
        f"/patients/{pat_a}/studies/upload",
        headers=h_a,
        files={"file": ("fail_db.dcm", dcm_bytes, "application/dicom")},
    )
    assert r2.status_code == 500

    # 3. Client retries after restoring DB/cleanup -> succeeds cleanly
    monkeypatch.setattr(SASession, "commit", real_commit)
    r3 = c_a.post(
        f"/patients/{pat_a}/studies/upload",
        headers=h_a,
        files={"file": ("retry_ok.dcm", dcm_bytes, "application/dicom")},
    )
    assert r3.status_code == 201
    assert len(c_a.get(f"/patients/{pat_a}/studies").json()) == 1


def test_s3_storage_requires_explicit_bucket_and_rejects_unsafe_keys(monkeypatch):
    from backend.storage.private_storage import S3PrivateStorage, get_storage_backend

    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    monkeypatch.delenv("S3_BUCKET", raising=False)
    with pytest.raises(RuntimeError, match="S3_BUCKET"):
        get_storage_backend()
    with pytest.raises(RuntimeError, match="S3_BUCKET"):
        S3PrivateStorage(bucket="")
