"""
Unified ECG Ingestion & Canonical Normalization Adapter (Phase 4A).

Converts supported clinical & research ECG uploads (WFDB, DICOM 12-lead Waveform,
explicit-metadata JSON, explicit-metadata CSV) into the canonical input expected by
Baseline 1D CNN:
- shape: (12, 1000) float32
- lead order: [I, II, III, aVR, aVL, aVF, V1, V2, V3, V4, V5, V6]
- sampling rate: 100 Hz (10.0 seconds)
- physical units: millivolts (mV)

Also supports PDF ECG reports as document-only uploads (`ai_analyzable = False`).
Does NOT modify ModelService, norm_stats.json, model weights, or Grad-CAM.
"""

import csv
import io
import json
import math
import os
import tempfile
import zipfile
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pydicom
import wfdb
from scipy import signal as scipy_signal

from backend.config import EXPECTED_SIGNAL_LENGTH, LEAD_NAMES, MAX_ECG_UPLOAD_BYTES, SAMPLING_RATE_HZ

CANONICAL_LEADS: List[str] = list(LEAD_NAMES)

_LEAD_ALIASES: Dict[str, str] = {
    "i": "I",
    "lead i": "I",
    "mdc_ecg_lead_i": "I",
    "2:1": "I",
    "131329": "I",
    "ii": "II",
    "lead ii": "II",
    "mdc_ecg_lead_ii": "II",
    "2:2": "II",
    "131330": "II",
    "iii": "III",
    "lead iii": "III",
    "mdc_ecg_lead_iii": "III",
    "2:61": "III",
    "131389": "III",
    "avr": "aVR",
    "lead avr": "aVR",
    "mdc_ecg_lead_avr": "aVR",
    "2:62": "aVR",
    "131390": "aVR",
    "avl": "aVL",
    "lead avl": "aVL",
    "mdc_ecg_lead_avl": "aVL",
    "2:63": "aVL",
    "131391": "aVL",
    "avf": "aVF",
    "lead avf": "aVF",
    "mdc_ecg_lead_avf": "aVF",
    "2:64": "aVF",
    "131392": "aVF",
    "v1": "V1",
    "lead v1": "V1",
    "mdc_ecg_lead_v1": "V1",
    "2:3": "V1",
    "131331": "V1",
    "v2": "V2",
    "lead v2": "V2",
    "mdc_ecg_lead_v2": "V2",
    "2:4": "V2",
    "131332": "V2",
    "v3": "V3",
    "lead v3": "V3",
    "mdc_ecg_lead_v3": "V3",
    "2:5": "V3",
    "131333": "V3",
    "v4": "V4",
    "lead v4": "V4",
    "mdc_ecg_lead_v4": "V4",
    "2:6": "V4",
    "131334": "V4",
    "v5": "V5",
    "lead v5": "V5",
    "mdc_ecg_lead_v5": "V5",
    "2:7": "V5",
    "131335": "V5",
    "v6": "V6",
    "lead v6": "V6",
    "mdc_ecg_lead_v6": "V6",
    "2:8": "V6",
    "131336": "V6",
}

_UNIT_SCALE_TO_MV: Dict[str, float] = {
    "mv": 1.0,
    "millivolt": 1.0,
    "millivolts": 1.0,
    "uv": 0.001,
    "microvolt": 0.001,
    "microvolts": 0.001,
    "µv": 0.001,
    "v": 1000.0,
    "volt": 1000.0,
    "volts": 1000.0,
}


class ECGIngestionError(ValueError):
    """Raised when an uploaded ECG file fails validation or format conversion."""


@dataclass
class IngestedECGResult:
    source_format: str
    content_type: str
    ai_analyzable: bool
    validation_status: str
    waveform: Optional[np.ndarray] = None  # float32 (12, 1000) in mV when ai_analyzable=True
    lead_names: List[str] = field(default_factory=lambda: list(CANONICAL_LEADS))
    sampling_rate_hz: int = SAMPLING_RATE_HZ
    units: str = "mV"
    duration_seconds: float = 10.0
    warnings: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


def normalize_lead_name(raw_name: str) -> str:
    """Map a lead label or standard MDC code to canonical PTB-XL lead name."""
    if not raw_name or not isinstance(raw_name, str):
        raise ECGIngestionError("Missing ECG lead name.")
    key = raw_name.strip().lower()
    if key in _LEAD_ALIASES:
        return _LEAD_ALIASES[key]
    raise ECGIngestionError(f"Unsupported or ambiguous ECG lead name: '{raw_name}'.")


def unit_scale_to_mv(unit_str: Optional[str]) -> float:
    """Return multiplier converting `unit_str` into millivolts (mV)."""
    if not unit_str or not isinstance(unit_str, str):
        raise ECGIngestionError("Missing physical unit metadata; cannot assume millivolts.")
    key = unit_str.strip().lower()
    if key in _UNIT_SCALE_TO_MV:
        return _UNIT_SCALE_TO_MV[key]
    raise ECGIngestionError(f"Unsupported physical voltage unit: '{unit_str}'.")


def reorder_leads_canonical(
    signal_ch_first: np.ndarray,
    source_leads: List[str],
) -> Tuple[np.ndarray, List[str]]:
    """Reorder a (C, N) signal to canonical 12-lead order [I..V6]."""
    if len(source_leads) != signal_ch_first.shape[0]:
        raise ECGIngestionError(
            f"Lead count mismatch: {len(source_leads)} lead names vs {signal_ch_first.shape[0]} channels."
        )

    mapped_indices: Dict[str, int] = {}
    for idx, raw_lead in enumerate(source_leads):
        canonical = normalize_lead_name(raw_lead)
        if canonical in mapped_indices:
            raise ECGIngestionError(f"Duplicate ECG lead '{canonical}' in upload.")
        mapped_indices[canonical] = idx

    missing = [lead for lead in CANONICAL_LEADS if lead not in mapped_indices]
    if missing:
        raise ECGIngestionError(f"Missing required ECG leads: {', '.join(missing)}.")

    reordered = np.stack([signal_ch_first[mapped_indices[lead]] for lead in CANONICAL_LEADS], axis=0)
    warnings: List[str] = []
    if [normalize_lead_name(l) for l in source_leads[:12]] != CANONICAL_LEADS:
        warnings.append("Source leads were reordered to canonical [I, II, III, aVR, aVL, aVF, V1..V6].")
    return reordered.astype(np.float32), warnings


def resample_and_window_10s(
    signal_12xN: np.ndarray,
    source_fs: float,
) -> Tuple[np.ndarray, List[str]]:
    """Resample (12, N) mV signal to 100 Hz using anti-aliased filtering and extract 1,000 samples."""
    if source_fs <= 0 or not math.isfinite(source_fs):
        raise ECGIngestionError(f"Invalid sampling frequency: {source_fs}.")

    n_samples = signal_12xN.shape[1]
    duration_s = n_samples / float(source_fs)
    if duration_s < 10.0 - 1e-4:
        raise ECGIngestionError(
            f"Recording duration {duration_s:.2f}s is shorter than the required 10.0s."
        )

    warnings: List[str] = []
    working = signal_12xN.astype(np.float64)

    if abs(source_fs - SAMPLING_RATE_HZ) > 1e-3:
        fs_int = int(round(source_fs))
        if abs(source_fs - fs_int) < 1e-3 and fs_int > 0:
            gcd = math.gcd(SAMPLING_RATE_HZ, fs_int)
            up = SAMPLING_RATE_HZ // gcd
            down = fs_int // gcd
            working = scipy_signal.resample_poly(working, up=up, down=down, axis=1, padtype="line")
        else:
            target_len = max(EXPECTED_SIGNAL_LENGTH, int(round(n_samples * SAMPLING_RATE_HZ / source_fs)))
            working = scipy_signal.resample(working, num=target_len, axis=1)
        warnings.append(f"Resampled recording from {source_fs:g} Hz to {SAMPLING_RATE_HZ} Hz.")

    if working.shape[1] < EXPECTED_SIGNAL_LENGTH:
        raise ECGIngestionError("Resampled recording has fewer than 1,000 samples.")

    if working.shape[1] > EXPECTED_SIGNAL_LENGTH:
        warnings.append(
            f"Recording duration ({duration_s:.2f}s) exceeded 10.0s; extracted first 10.0s (1,000 samples)."
        )

    windowed = working[:, :EXPECTED_SIGNAL_LENGTH].astype(np.float32)
    if not np.isfinite(windowed).all():
        raise ECGIngestionError("Converted ECG waveform contains NaN or Infinite values.")

    return windowed, warnings


def _ingest_pdf(raw_bytes: bytes) -> IngestedECGResult:
    if not raw_bytes.startswith(b"%PDF-"):
        raise ECGIngestionError("Invalid PDF signature; file does not start with %PDF-.")
    return IngestedECGResult(
        source_format="pdf",
        content_type="application/pdf",
        ai_analyzable=False,
        validation_status="document_only",
        waveform=None,
        sampling_rate_hz=0,
        units="n/a",
        duration_seconds=0.0,
        warnings=["PDF stored as a reference document only (not AI-analyzable)."],
        metadata={"document_only": True},
    )


def _ingest_json(raw_bytes: bytes) -> IngestedECGResult:
    try:
        parsed = json.loads(raw_bytes.decode("utf-8"))
    except Exception as exc:
        raise ECGIngestionError(f"Invalid JSON syntax: {exc}") from exc

    if not isinstance(parsed, dict):
        raise ECGIngestionError(
            "Uploaded JSON ECG study must be an object with 'waveform' (or 'signal') and explicit "
            "'sampling_rate_hz', 'units', and 'leads' metadata."
        )

    candidate = parsed.get("waveform") if "waveform" in parsed else parsed.get("signal")
    if not isinstance(candidate, list) or not candidate:
        raise ECGIngestionError("JSON must include a non-empty 2D 'waveform' or 'signal' array.")

    fs = parsed.get("sampling_rate_hz")
    units = parsed.get("units")
    leads = parsed.get("leads") or parsed.get("lead_names")

    if fs is None or units is None or not isinstance(leads, list):
        raise ECGIngestionError(
            "JSON upload requires explicit 'sampling_rate_hz', 'units', and 'leads' metadata "
            "(cannot assume units or lead order)."
        )

    try:
        arr = np.array(candidate, dtype=np.float64)
    except Exception as exc:
        raise ECGIngestionError(f"Non-numeric values in JSON waveform: {exc}") from exc

    if arr.ndim != 2 or not np.isfinite(arr).all():
        raise ECGIngestionError("JSON waveform must be a finite 2D numeric array.")

    if arr.shape[0] == len(leads):
        ch_first = arr
    elif arr.shape[1] == len(leads):
        ch_first = arr.T
    else:
        raise ECGIngestionError(
            f"JSON waveform shape {arr.shape} does not match {len(leads)} declared leads."
        )

    scale = unit_scale_to_mv(str(units))
    ch_mv = ch_first * scale
    reordered, lead_warnings = reorder_leads_canonical(ch_mv, [str(x) for x in leads])
    waveform, rs_warnings = resample_and_window_10s(reordered, float(fs))

    return IngestedECGResult(
        source_format="json",
        content_type="application/json",
        ai_analyzable=True,
        validation_status="valid",
        waveform=waveform,
        warnings=lead_warnings + rs_warnings,
        metadata={
            "source_sampling_rate_hz": float(fs),
            "source_units": str(units),
            "source_leads": [str(x) for x in leads],
        },
    )


def _ingest_csv(raw_bytes: bytes) -> IngestedECGResult:
    try:
        text = raw_bytes.decode("utf-8-sig")
    except Exception as exc:
        raise ECGIngestionError(f"CSV must be UTF-8 encoded: {exc}") from exc

    meta: Dict[str, str] = {}
    data_lines: List[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            comment = stripped.lstrip("#").strip()
            sep = ":" if ":" in comment else ("=" if "=" in comment else None)
            if sep:
                k, v = comment.split(sep, 1)
                meta[k.strip().lower()] = v.strip()
        else:
            data_lines.append(stripped)

    if "sampling_rate_hz" not in meta or "units" not in meta:
        raise ECGIngestionError(
            "CSV upload requires explicit '# sampling_rate_hz: <Hz>' and '# units: <mV|uV|V>' metadata headers."
        )

    if len(data_lines) < 2:
        raise ECGIngestionError("CSV must contain a header row and numeric sample rows.")

    reader = csv.reader(data_lines)
    headers = [h.strip() for h in next(reader)]
    if len(headers) < 12:
        raise ECGIngestionError(f"CSV header must include 12 named ECG leads, got {len(headers)}.")

    rows: List[List[float]] = []
    for row_idx, row in enumerate(reader, start=1):
        if len(row) != len(headers):
            raise ECGIngestionError(f"CSV row {row_idx} column count mismatch.")
        try:
            vals = [float(x) for x in row]
        except ValueError as exc:
            raise ECGIngestionError(f"Non-numeric value in CSV row {row_idx}: {exc}") from exc
        rows.append(vals)

    arr = np.array(rows, dtype=np.float64).T  # (C, N)
    if not np.isfinite(arr).all():
        raise ECGIngestionError("CSV waveform contains NaN or Infinite values.")

    scale = unit_scale_to_mv(meta["units"])
    fs = float(meta["sampling_rate_hz"])
    reordered, lead_warnings = reorder_leads_canonical(arr * scale, headers)
    waveform, rs_warnings = resample_and_window_10s(reordered, fs)

    return IngestedECGResult(
        source_format="csv",
        content_type="text/csv",
        ai_analyzable=True,
        validation_status="valid",
        waveform=waveform,
        warnings=lead_warnings + rs_warnings,
        metadata={
            "source_sampling_rate_hz": fs,
            "source_units": meta["units"],
            "source_leads": headers,
        },
    )


def _ingest_wfdb_dir(tmp_dir: str, record_base: str) -> IngestedECGResult:
    hea_path = os.path.join(tmp_dir, f"{record_base}.hea")
    if not os.path.isfile(hea_path):
        raise ECGIngestionError("WFDB header (.hea) file missing.")

    # Guard against .hea referencing external paths
    with open(hea_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if line.strip().startswith("#"):
                continue
            tokens = line.strip().split()
            if tokens and ("/" in tokens[0] or "\\" in tokens[0] or ".." in tokens[0]):
                raise ECGIngestionError("Unsafe file reference in WFDB header.")

    try:
        p_signal, fields = wfdb.rdsamp(os.path.join(tmp_dir, record_base))
    except Exception as exc:
        raise ECGIngestionError(f"Failed to parse WFDB record: {exc}") from exc

    if p_signal is None or p_signal.ndim != 2:
        raise ECGIngestionError("WFDB record did not yield a 2D signal array.")

    sig_names = fields.get("sig_name") or []
    units_list = fields.get("units") or []
    fs = float(fields.get("fs") or 0.0)

    if len(units_list) != p_signal.shape[1]:
        raise ECGIngestionError("WFDB record is missing per-channel physical unit metadata.")

    ch_first = np.array(p_signal, dtype=np.float64).T
    if not np.isfinite(ch_first).all():
        raise ECGIngestionError("WFDB signal contains NaN or Infinite values.")

    for ch_idx, unit_str in enumerate(units_list):
        ch_first[ch_idx] = ch_first[ch_idx] * unit_scale_to_mv(unit_str)

    reordered, lead_warnings = reorder_leads_canonical(ch_first, [str(s) for s in sig_names])
    waveform, rs_warnings = resample_and_window_10s(reordered, fs)

    return IngestedECGResult(
        source_format="wfdb",
        content_type="application/octet-stream",
        ai_analyzable=True,
        validation_status="valid",
        waveform=waveform,
        warnings=lead_warnings + rs_warnings,
        metadata={
            "source_sampling_rate_hz": fs,
            "source_units": list(units_list),
            "source_leads": list(sig_names),
        },
    )


def _ingest_wfdb_zip(raw_bytes: bytes) -> IngestedECGResult:
    max_uncompressed = MAX_ECG_UPLOAD_BYTES * 3
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile as exc:
        raise ECGIngestionError(f"Invalid WFDB ZIP archive: {exc}") from exc

    with zf:
        infos = zf.infolist()
        if len(infos) == 0 or len(infos) > 10:
            raise ECGIngestionError("WFDB ZIP must contain between 1 and 10 entries.")

        total_uncompressed = sum(i.file_size for i in infos)
        if total_uncompressed > max_uncompressed:
            raise ECGIngestionError("WFDB ZIP uncompressed size exceeds safety limit.")

        with tempfile.TemporaryDirectory(prefix="ecg_wfdb_") as tmp_dir:
            hea_bases: List[str] = []
            for info in infos:
                if info.is_dir():
                    continue
                if ".." in info.filename or info.filename.startswith("/") or info.filename.startswith("\\"):
                    raise ECGIngestionError("Unsafe path detected inside WFDB ZIP archive.")
                base_name = os.path.basename(info.filename)
                if not base_name:
                    continue
                ext = os.path.splitext(base_name)[1].lower()
                if ext not in {".hea", ".dat"}:
                    raise ECGIngestionError(f"Unexpected file '{base_name}' in WFDB ZIP (only .hea and .dat allowed).")
                target = os.path.join(tmp_dir, base_name)
                with zf.open(info) as src, open(target, "wb") as dst:
                    dst.write(src.read())
                if ext == ".hea":
                    hea_bases.append(os.path.splitext(base_name)[0])

            if len(hea_bases) != 1:
                raise ECGIngestionError("WFDB ZIP must contain exactly one .hea header file.")
            return _ingest_wfdb_dir(tmp_dir, hea_bases[0])


def _ingest_wfdb_pair(
    primary_bytes: bytes,
    primary_name: str,
    secondary_bytes: bytes,
    secondary_name: str,
) -> IngestedECGResult:
    ext1 = os.path.splitext(primary_name)[1].lower()
    ext2 = os.path.splitext(secondary_name)[1].lower()
    if {ext1, ext2} != {".hea", ".dat"}:
        raise ECGIngestionError("WFDB paired upload requires one .hea file and one .dat file.")

    base1 = os.path.splitext(os.path.basename(primary_name))[0]
    base2 = os.path.splitext(os.path.basename(secondary_name))[0]
    if base1 != base2:
        raise ECGIngestionError("WFDB .hea and .dat filenames must share the same record basename.")

    with tempfile.TemporaryDirectory(prefix="ecg_wfdb_pair_") as tmp_dir:
        with open(os.path.join(tmp_dir, os.path.basename(primary_name)), "wb") as f1:
            f1.write(primary_bytes)
        with open(os.path.join(tmp_dir, os.path.basename(secondary_name)), "wb") as f2:
            f2.write(secondary_bytes)
        return _ingest_wfdb_dir(tmp_dir, base1)


def _ingest_dicom(raw_bytes: bytes) -> IngestedECGResult:
    try:
        ds = pydicom.dcmread(io.BytesIO(raw_bytes), force=False)
    except Exception as exc:
        raise ECGIngestionError(f"Invalid DICOM file: {exc}") from exc

    sop_uid = str(getattr(ds, "SOPClassUID", ""))
    if sop_uid == "1.2.840.10008.5.1.4.1.1.104.1":
        raise ECGIngestionError(
            "Encapsulated PDF DICOM objects do not contain digital ECG waveforms and are not AI-analyzable."
        )

    wf_seq = getattr(ds, "WaveformSequence", None)
    if not wf_seq or len(wf_seq) == 0:
        raise ECGIngestionError("DICOM file does not contain a WaveformSequence.")

    wf_item = wf_seq[0]
    fs = float(getattr(wf_item, "SamplingFrequency", 0.0) or 0.0)
    n_channels = int(getattr(wf_item, "NumberOfWaveformChannels", 0) or 0)
    n_samples = int(getattr(wf_item, "NumberOfWaveformSamples", 0) or 0)
    bits_alloc = int(getattr(wf_item, "WaveformBitsAllocated", 16) or 16)
    sample_interp = str(getattr(wf_item, "WaveformSampleInterpretation", "SS") or "SS").upper()
    ch_defs = getattr(wf_item, "ChannelDefinitionSequence", None)
    wf_data = getattr(wf_item, "WaveformData", None)

    if fs <= 0 or n_channels < 12 or n_samples <= 0 or not ch_defs or not wf_data:
        raise ECGIngestionError("Incomplete DICOM WaveformSequence metadata or missing WaveformData.")
    if len(ch_defs) != n_channels:
        raise ECGIngestionError("DICOM ChannelDefinitionSequence length does not match channel count.")

    dtype_map = {
        (16, "SS"): np.int16,
        (16, "US"): np.uint16,
        (32, "SL"): np.int32,
        (32, "UL"): np.uint32,
        (32, "FL"): np.float32,
    }
    np_dtype = dtype_map.get((bits_alloc, sample_interp))
    if np_dtype is None:
        raise ECGIngestionError(
            f"Unsupported DICOM waveform encoding (bits={bits_alloc}, interpretation={sample_interp})."
        )

    is_little = getattr(ds, "is_little_endian", True)
    np_dtype = np.dtype(np_dtype).newbyteorder("<" if is_little else ">")
    raw_arr = np.frombuffer(wf_data, dtype=np_dtype)
    expected_len = n_samples * n_channels
    if raw_arr.size < expected_len:
        raise ECGIngestionError("DICOM WaveformData buffer is shorter than declared sample count.")

    samples_x_ch = raw_arr[:expected_len].reshape(n_samples, n_channels).astype(np.float64)
    ch_first_mv = np.zeros((n_channels, n_samples), dtype=np.float64)
    source_leads: List[str] = []

    for idx, ch_def in enumerate(ch_defs):
        src_seq = getattr(ch_def, "ChannelSourceSequence", None)
        if not src_seq:
            raise ECGIngestionError(f"DICOM channel {idx} is missing ChannelSourceSequence.")
        src_item = src_seq[0]
        code_val = str(getattr(src_item, "CodeValue", "")).strip()
        code_meaning = str(getattr(src_item, "CodeMeaning", "")).strip()

        lead_label = None
        for candidate in (code_val, code_meaning):
            if candidate and candidate.lower() in _LEAD_ALIASES:
                lead_label = candidate
                break
        if lead_label is None:
            raise ECGIngestionError(
                f"Unsupported DICOM lead code (CodeValue='{code_val}', CodeMeaning='{code_meaning}')."
            )
        source_leads.append(lead_label)

        sensitivity = float(getattr(ch_def, "ChannelSensitivity", 1.0) or 1.0)
        corr = float(getattr(ch_def, "ChannelSensitivityCorrectionFactor", 1.0) or 1.0)
        baseline = float(getattr(ch_def, "ChannelBaseline", 0.0) or 0.0)

        units_seq = getattr(ch_def, "ChannelSensitivityUnitsSequence", None)
        if not units_seq:
            raise ECGIngestionError(f"DICOM channel {idx} is missing ChannelSensitivityUnitsSequence.")
        unit_code = str(getattr(units_seq[0], "CodeValue", "") or getattr(units_seq[0], "CodeMeaning", ""))
        scale_mv = unit_scale_to_mv(unit_code)

        ch_first_mv[idx] = (samples_x_ch[:, idx] + baseline) * sensitivity * corr * scale_mv

    reordered, lead_warnings = reorder_leads_canonical(ch_first_mv, source_leads)
    waveform, rs_warnings = resample_and_window_10s(reordered, fs)

    return IngestedECGResult(
        source_format="dicom",
        content_type="application/dicom",
        ai_analyzable=True,
        validation_status="valid",
        waveform=waveform,
        warnings=lead_warnings + rs_warnings,
        metadata={
            "source_sampling_rate_hz": fs,
            "sop_class_uid": sop_uid,
            "source_leads": source_leads,
            "n_source_samples": n_samples,
        },
    )


def ingest_ecg_upload(
    filename: str,
    raw_bytes: bytes,
    secondary_filename: Optional[str] = None,
    secondary_bytes: Optional[bytes] = None,
) -> IngestedECGResult:
    """Validate and convert an uploaded ECG file or WFDB pair into canonical form."""
    if not raw_bytes:
        raise ECGIngestionError("Uploaded file is empty.")
    if len(raw_bytes) > MAX_ECG_UPLOAD_BYTES:
        raise ECGIngestionError(f"File exceeds maximum allowed size ({MAX_ECG_UPLOAD_BYTES} bytes).")
    if secondary_bytes is not None and len(secondary_bytes) > MAX_ECG_UPLOAD_BYTES:
        raise ECGIngestionError("Secondary file exceeds maximum allowed size.")

    ext = os.path.splitext(filename or "")[1].lower()

    if secondary_filename and secondary_bytes is not None:
        return _ingest_wfdb_pair(raw_bytes, filename, secondary_bytes, secondary_filename)

    if ext == ".pdf":
        return _ingest_pdf(raw_bytes)
    if ext == ".json":
        return _ingest_json(raw_bytes)
    if ext == ".csv":
        return _ingest_csv(raw_bytes)
    if ext == ".zip":
        return _ingest_wfdb_zip(raw_bytes)
    if ext == ".dcm":
        return _ingest_dicom(raw_bytes)
    if ext in {".hea", ".dat"}:
        raise ECGIngestionError(
            "WFDB uploads require both .hea and .dat files (upload as a .zip archive or select both files)."
        )

    raise ECGIngestionError(
        f"Unsupported file extension '{ext or 'none'}'. Supported: .dcm, .zip (.hea+.dat), .pdf, .csv, .json."
    )
