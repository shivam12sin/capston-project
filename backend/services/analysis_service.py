"""
Persistent AI Analysis Service (Phase 4B).

Coordinates authorized ECGStudy access, normalized waveform loading, existing
ModelService inference & GradCAM1D explainability, and durable persistence in
predictions/explanations without modifying research algorithms or model weights.
"""

from datetime import datetime, timezone
import io
import json
import logging
import math
import threading
from typing import Any, Dict, List, Optional
import uuid

from fastapi import HTTPException, status
import numpy as np
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.config import (
    CHECKPOINT_PATH,
    DECISION_THRESHOLD,
    EXPECTED_SIGNAL_LENGTH,
    LEAD_NAMES,
    MODEL_NAME,
    NUM_LEADS as EXPECTED_LEADS,
    SAMPLING_RATE_HZ,
    TARGET_LABELS,
    TEMPERATURE,
)
from backend.models.audit import AuditEvent
from backend.models.doctor import Doctor
from backend.models.ecg_study import ECGStudy
from backend.models.explanation import Explanation
from backend.models.patient import Patient
from backend.models.prediction import Prediction
from backend.schemas import (
    AnalysisExplanationResponse,
    AnalysisResponse,
    StudyWaveformResponse,
)
from backend.security.authorization import require_clinic_membership, require_patient_access
from backend.services.model_service import model_service
from backend.services.study_service import load_normalized_waveform
from backend.storage.private_storage import build_storage_key, get_storage_backend

MODEL_VERSION = "baseline_1dcnn_best.pt"
logger = logging.getLogger(__name__)
ANALYSIS_DISCLAIMER = (
    "Calibrated multi-label model probabilities (T=1.113) and Grad-CAM temporal attribution "
    "are decision-support outputs for research/educational use, not a definitive clinical diagnosis "
    "or causal proof."
)

_study_locks_guard = threading.Lock()
_study_locks: Dict[str, threading.Lock] = {}


def _get_study_lock(study_id: str) -> threading.Lock:
    with _study_locks_guard:
        lock = _study_locks.get(study_id)
        if lock is None:
            lock = threading.Lock()
            _study_locks[study_id] = lock
        return lock


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _audit(db: Session, event_type: str, actor_doctor_id: str, detail: str, ref_id: Optional[str] = None) -> None:
    db.add(
        AuditEvent(
            event_type=event_type,
            actor_doctor_id=actor_doctor_id,
            report_id=ref_id,
            detail=detail[:500],
            created_at_utc=_utc_now_iso(),
        )
    )


def _validate_probabilities(probs: Dict[str, float]) -> Dict[str, float]:
    """Validate all 5 PTB-XL class probabilities are finite and within [0, 1]."""
    if not isinstance(probs, dict):
        raise ValueError("Model output probabilities must be a dictionary.")
    validated: Dict[str, float] = {}
    for label in TARGET_LABELS:
        if label not in probs:
            raise ValueError(f"Missing probability for class '{label}'.")
        val = float(probs[label])
        if not math.isfinite(val) or val < 0.0 or val > 1.0:
            raise ValueError(f"Invalid probability value for class '{label}': {val}.")
        validated[label] = val
    return validated


def _validate_heatmap(heatmap: Any) -> np.ndarray:
    """Validate Grad-CAM output is a 1D finite float32 array of length 1000."""
    arr = np.asarray(heatmap, dtype=np.float32)
    if arr.shape != (EXPECTED_SIGNAL_LENGTH,):
        raise ValueError(f"Grad-CAM heatmap shape {arr.shape} does not match ({EXPECTED_SIGNAL_LENGTH},).")
    if not np.isfinite(arr).all():
        raise ValueError("Grad-CAM heatmap contains non-finite values.")
    return arr


def _serialize_npy_f32(arr: np.ndarray) -> bytes:
    buf = io.BytesIO()
    np.save(buf, arr.astype(np.float32, copy=False), allow_pickle=False)
    return buf.getvalue()


def _safe_load_heatmap_npy(raw_bytes: bytes) -> np.ndarray:
    arr = np.load(io.BytesIO(raw_bytes), allow_pickle=False)
    if not isinstance(arr, np.ndarray) or arr.shape != (EXPECTED_SIGNAL_LENGTH,) or arr.dtype != np.float32:
        raise ValueError("Stored Grad-CAM heatmap violates canonical (1000,) float32 contract.")
    if not np.isfinite(arr).all():
        raise ValueError("Stored Grad-CAM heatmap contains non-finite values.")
    return arr


def _load_authorized_study(db: Session, study_id: str, doctor_id: str) -> tuple[ECGStudy, Patient]:
    study = db.execute(select(ECGStudy).where(ECGStudy.id == study_id)).scalar_one_or_none()
    if study is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ECG study not found.")
    require_clinic_membership(study.clinic_id, doctor_id, db=db)

    patient = db.execute(select(Patient).where(Patient.id == study.patient_id)).scalar_one_or_none()
    if patient is None or patient.clinic_id != study.clinic_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Associated patient record was not found in this clinic.",
        )
    return study, patient


def _prediction_to_response(
    db: Session,
    pred: Prediction,
    reused_existing: bool = False,
) -> AnalysisResponse:
    doctor_name: Optional[str] = None
    if pred.requested_by_doctor_id:
        doc = db.execute(select(Doctor).where(Doctor.id == pred.requested_by_doctor_id)).scalar_one_or_none()
        if doc is not None:
            doctor_name = doc.full_name

    has_exp = (
        db.execute(select(Explanation.id).where(Explanation.prediction_id == pred.id)).scalar_one_or_none()
        is not None
    )

    cal_probs: Dict[str, float] = {}
    if pred.calibrated_probs_json:
        try:
            cal_probs = json.loads(pred.calibrated_probs_json)
        except json.JSONDecodeError:
            cal_probs = {}
    elif pred.status == "COMPLETED" and pred.prob_norm is not None:
        cal_probs = {
            "NORM": float(pred.prob_norm),
            "MI": float(pred.prob_mi or 0.0),
            "STTC": float(pred.prob_sttc or 0.0),
            "CD": float(pred.prob_cd or 0.0),
            "HYP": float(pred.prob_hyp or 0.0),
        }

    raw_probs: Dict[str, float] = {}
    if pred.raw_probs_json:
        try:
            raw_probs = json.loads(pred.raw_probs_json)
        except json.JSONDecodeError:
            raw_probs = {}

    binary_preds: Dict[str, bool] = {}
    if pred.binary_preds_json:
        try:
            binary_preds = json.loads(pred.binary_preds_json)
        except json.JSONDecodeError:
            binary_preds = {}

    model_cfg: Dict[str, Any] = {}
    if pred.model_config_json:
        try:
            model_cfg = json.loads(pred.model_config_json)
        except json.JSONDecodeError:
            model_cfg = {}

    pred_prob: Optional[float] = None
    if pred.predicted_class and pred.predicted_class in cal_probs:
        pred_prob = float(cal_probs[pred.predicted_class])

    return AnalysisResponse(
        id=pred.id,
        study_id=pred.study_id,
        patient_id=pred.patient_id,
        clinic_id=pred.clinic_id,
        requested_by_doctor_id=pred.requested_by_doctor_id,
        requested_by_doctor_name=doctor_name,
        status=pred.status,
        predicted_class=pred.predicted_class,
        predicted_class_probability=pred_prob,
        probabilities=cal_probs,
        raw_probabilities=raw_probs,
        binary_predictions=binary_preds,
        model_name=pred.model_name,
        model_version=pred.model_version,
        temperature=pred.temperature,
        decision_threshold=pred.decision_threshold,
        model_configuration=model_cfg,
        latency_ms=pred.latency_ms,
        has_explanation=has_exp,
        error_message=pred.error_message,
        reused_existing=reused_existing,
        created_at_utc=pred.created_at_utc,
        completed_at_utc=pred.completed_at_utc,
    )


def get_study_waveform(db: Session, study_id: str, doctor_id: str) -> StudyWaveformResponse:
    """Return the normalized (12, 1000) waveform for an authorized AI-analyzable study."""
    _load_authorized_study(db, study_id, doctor_id)
    arr = load_normalized_waveform(db, study_id, doctor_id)
    return StudyWaveformResponse(
        study_id=study_id,
        leads=list(LEAD_NAMES),
        sampling_rate_hz=SAMPLING_RATE_HZ,
        num_samples=EXPECTED_SIGNAL_LENGTH,
        waveform=arr.tolist(),
    )


def run_study_analysis(
    db: Session,
    study_id: str,
    doctor_id: str,
    idempotency_key: Optional[str] = None,
    force_new: bool = False,
) -> AnalysisResponse:
    """Execute or reuse a persistent AI analysis + Grad-CAM explanation for an ECG study."""
    clean_idem = (idempotency_key or "").strip()[:128] or None

    study_lock = _get_study_lock(study_id)
    with study_lock:
        # Phase 1: Short DB validation & state reservation
        study, patient = _load_authorized_study(db, study_id, doctor_id)
        if study.status != "active":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot analyze an inactive or archived ECG study.",
            )
        if not study.ai_analyzable or study.validation_status != "valid" or not study.normalized_storage_key:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This study is not AI-analyzable (e.g., PDF document-only or failed validation).",
            )

        if clean_idem:
            existing_idem = db.execute(
                select(Prediction).where(
                    Prediction.study_id == study_id,
                    Prediction.idempotency_key == clean_idem,
                    Prediction.status.in_(["COMPLETED", "PROCESSING", "PENDING"]),
                )
            ).scalar_one_or_none()
            if existing_idem is not None:
                return _prediction_to_response(db, existing_idem, reused_existing=True)

        active_run = db.execute(
            select(Prediction)
            .where(
                Prediction.study_id == study_id,
                Prediction.status.in_(["PROCESSING", "PENDING"]),
            )
            .order_by(Prediction.created_at_utc.desc())
        ).scalars().first()
        if active_run is not None:
            return _prediction_to_response(db, active_run, reused_existing=True)

        if not force_new:
            latest_completed = db.execute(
                select(Prediction)
                .where(Prediction.study_id == study_id, Prediction.status == "COMPLETED")
                .order_by(Prediction.created_at_utc.desc())
            ).scalars().first()
            if latest_completed is not None:
                return _prediction_to_response(db, latest_completed, reused_existing=True)

        analysis_id = f"ana_{uuid.uuid4().hex[:16]}"
        model_cfg = {
            "model_name": MODEL_NAME,
            "model_version": MODEL_VERSION,
            "checkpoint": CHECKPOINT_PATH.split("/")[-1].split("\\")[-1],
            "temperature": TEMPERATURE,
            "decision_threshold": DECISION_THRESHOLD,
            "target_labels": list(TARGET_LABELS),
            "canonical_leads": list(LEAD_NAMES),
            "sampling_rate_hz": SAMPLING_RATE_HZ,
            "num_samples": EXPECTED_SIGNAL_LENGTH,
        }
        pred = Prediction(
            id=analysis_id,
            study_id=study.id,
            patient_id=patient.id,
            clinic_id=study.clinic_id,
            requested_by_doctor_id=doctor_id,
            status="PROCESSING",
            model_name=MODEL_NAME,
            model_version=MODEL_VERSION,
            model_config_json=json.dumps(model_cfg),
            temperature=TEMPERATURE,
            decision_threshold=DECISION_THRESHOLD,
            idempotency_key=clean_idem,
            created_at_utc=_utc_now_iso(),
        )
        db.add(pred)
        _audit(
            db,
            "ANALYSIS_REQUESTED",
            doctor_id,
            f"Requested AI analysis {analysis_id} for study {study.id} (patient {patient.id})",
            ref_id=analysis_id,
        )
        try:
            db.commit()
        except IntegrityError:
            # Another worker process reserved an active PENDING/PROCESSING slot concurrently.
            db.rollback()
            concurrent_row = (
                db.execute(
                    select(Prediction)
                    .where(
                        Prediction.study_id == study_id,
                        Prediction.status.in_(["PROCESSING", "PENDING", "COMPLETED"]),
                    )
                    .order_by(Prediction.created_at_utc.desc())
                )
                .scalars()
                .first()
            )
            if concurrent_row is not None:
                return _prediction_to_response(db, concurrent_row, reused_existing=True)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An analysis is already in progress for this study.",
            )
        db.refresh(pred)

        # Phase 2: Load waveform, run existing ModelService + GradCAM1D, write heatmap to private storage
        # No long-held DB write transaction during inference.
        storage = get_storage_backend()
        heatmap_key: Optional[str] = None
        try:
            waveform = load_normalized_waveform(db, study.id, doctor_id)
            if (
                not isinstance(waveform, np.ndarray)
                or waveform.shape != (EXPECTED_LEADS, EXPECTED_SIGNAL_LENGTH)
                or waveform.dtype != np.float32
                or not np.isfinite(waveform).all()
            ):
                raise ValueError("Normalized ECG waveform failed canonical (12, 1000) float32 validation.")

            raw_probs, cal_probs, binary_preds, latency_ms, _ = model_service.predict(
                raw_signal=waveform,
                record_id=study.id,
                apply_calibration=True,
            )
            validated_cal = _validate_probabilities(cal_probs)
            validated_raw = _validate_probabilities(raw_probs)
            predicted_class = max(TARGET_LABELS, key=lambda lbl: validated_cal[lbl])

            heatmap_list, peak_time_s, summary, _ = model_service.explain(
                raw_signal=waveform,
                record_id=study.id,
                target_class=predicted_class,
            )
            heatmap_arr = _validate_heatmap(heatmap_list)

            heatmap_key = build_storage_key(
                study.clinic_id,
                study.id,
                f"gradcam_{analysis_id}.npy",
            )
            storage.put_bytes(
                heatmap_key,
                _serialize_npy_f32(heatmap_arr),
                content_type="application/octet-stream",
            )
        except HTTPException as exc:
            _mark_analysis_failed(db, pred.id, doctor_id, str(exc.detail))
            raise
        except Exception as exc:
            if heatmap_key:
                try:
                    storage.delete(heatmap_key)
                except Exception as cleanup_exc:
                    logger.warning(
                        "Failed to clean up orphaned Grad-CAM artifact %s after inference error: %s",
                        heatmap_key,
                        cleanup_exc,
                    )
            _mark_analysis_failed(db, pred.id, doctor_id, f"AI inference failed: {exc}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="AI analysis failed while processing the ECG waveform.",
            )

        # Phase 3: Persist prediction and explanation atomically
        try:
            pred_row = db.execute(select(Prediction).where(Prediction.id == analysis_id)).scalar_one()
            completed_at = _utc_now_iso()
            pred_row.status = "COMPLETED"
            pred_row.predicted_class = predicted_class
            pred_row.prob_norm = validated_cal["NORM"]
            pred_row.prob_mi = validated_cal["MI"]
            pred_row.prob_sttc = validated_cal["STTC"]
            pred_row.prob_cd = validated_cal["CD"]
            pred_row.prob_hyp = validated_cal["HYP"]
            pred_row.raw_probs_json = json.dumps(validated_raw)
            pred_row.calibrated_probs_json = json.dumps(validated_cal)
            pred_row.binary_preds_json = json.dumps(binary_preds)
            pred_row.latency_ms = float(round(latency_ms, 3))
            pred_row.completed_at_utc = completed_at
            pred_row.error_message = None

            explanation = Explanation(
                id=f"exp_{uuid.uuid4().hex[:16]}",
                prediction_id=pred_row.id,
                target_class=predicted_class,
                heatmap_storage_key=heatmap_key,
                peak_activation_time_s=float(peak_time_s),
                top_leads_json=json.dumps(summary.get("top_activating_leads", [])),
                model_name=MODEL_NAME,
                model_version=MODEL_VERSION,
                lead_names_json=json.dumps(list(LEAD_NAMES)),
                num_samples=EXPECTED_SIGNAL_LENGTH,
                sampling_rate_hz=SAMPLING_RATE_HZ,
                peak_sample_index=summary.get("peak_sample_index"),
                window_evaluated_json=json.dumps(summary.get("window_evaluated", [])),
                explanation_storage_format="npy",
                created_at_utc=completed_at,
            )
            db.add(explanation)
            _audit(
                db,
                "ANALYSIS_COMPLETED",
                doctor_id,
                f"Completed AI analysis {pred_row.id} for study {study.id} (predicted={predicted_class})",
                ref_id=pred_row.id,
            )
            db.commit()
            db.refresh(pred_row)
            return _prediction_to_response(db, pred_row, reused_existing=False)
        except Exception as exc:
            db.rollback()
            if heatmap_key:
                try:
                    storage.delete(heatmap_key)
                except Exception as cleanup_exc:
                    logger.warning(
                        "Failed to clean up orphaned Grad-CAM artifact %s after persistence error: %s",
                        heatmap_key,
                        cleanup_exc,
                    )
            _mark_analysis_failed(db, analysis_id, doctor_id, f"Failed to persist analysis results: {exc}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to persist AI analysis results.",
            )


def _mark_analysis_failed(db: Session, analysis_id: str, doctor_id: str, safe_reason: str) -> None:
    try:
        db.rollback()
        pred_row = db.execute(select(Prediction).where(Prediction.id == analysis_id)).scalar_one_or_none()
        if pred_row is not None and pred_row.status != "COMPLETED":
            pred_row.status = "FAILED"
            pred_row.error_message = safe_reason[:400]
            pred_row.completed_at_utc = _utc_now_iso()
            _audit(
                db,
                "ANALYSIS_FAILED",
                doctor_id,
                f"Analysis {analysis_id} failed: {safe_reason[:240]}",
                ref_id=analysis_id,
            )
            db.commit()
    except Exception:
        db.rollback()


def list_study_analyses(db: Session, study_id: str, doctor_id: str) -> List[AnalysisResponse]:
    study, _ = _load_authorized_study(db, study_id, doctor_id)
    rows = db.execute(
        select(Prediction)
        .where(Prediction.study_id == study.id)
        .order_by(Prediction.created_at_utc.desc())
    ).scalars().all()
    return [_prediction_to_response(db, row) for row in rows]


def list_patient_analyses(db: Session, patient_id: str, doctor_id: str) -> List[AnalysisResponse]:
    patient, _ = require_patient_access(patient_id, doctor_id, db=db)
    rows = db.execute(
        select(Prediction)
        .join(ECGStudy, Prediction.study_id == ECGStudy.id)
        .where(
            ECGStudy.patient_id == patient.id,
            ECGStudy.clinic_id == patient.clinic_id,
        )
        .order_by(Prediction.created_at_utc.desc())
    ).scalars().all()
    return [_prediction_to_response(db, row) for row in rows]


def _load_authorized_prediction(db: Session, analysis_id: str, doctor_id: str) -> tuple[Prediction, ECGStudy, Patient]:
    pred = db.execute(select(Prediction).where(Prediction.id == analysis_id)).scalar_one_or_none()
    if pred is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found.")

    study, patient = _load_authorized_study(db, pred.study_id, doctor_id)
    if pred.patient_id and pred.patient_id != patient.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found.")
    if pred.clinic_id and pred.clinic_id != study.clinic_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Analysis not found.")
    return pred, study, patient


def get_analysis_detail(db: Session, analysis_id: str, doctor_id: str) -> AnalysisResponse:
    pred, study, _ = _load_authorized_prediction(db, analysis_id, doctor_id)
    _audit(
        db,
        "ANALYSIS_VIEWED",
        doctor_id,
        f"Viewed analysis {pred.id} for study {study.id}",
        ref_id=pred.id,
    )
    db.commit()
    return _prediction_to_response(db, pred)


def get_analysis_explanation(db: Session, analysis_id: str, doctor_id: str) -> AnalysisExplanationResponse:
    pred, study, _ = _load_authorized_prediction(db, analysis_id, doctor_id)
    if pred.status != "COMPLETED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Explanation is unavailable because analysis status is '{pred.status}'.",
        )
    exp = db.execute(select(Explanation).where(Explanation.prediction_id == pred.id)).scalar_one_or_none()
    if exp is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Explanation not found.")

    storage = get_storage_backend()
    try:
        raw_bytes = storage.get_bytes(exp.heatmap_storage_key)
        heatmap_arr = _safe_load_heatmap_npy(raw_bytes)
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Stored Grad-CAM explanation artifact is missing.",
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Stored Grad-CAM explanation failed validation: {exc}",
        )

    top_leads: List[Dict[str, Any]] = []
    if exp.top_leads_json:
        try:
            top_leads = json.loads(exp.top_leads_json)
        except json.JSONDecodeError:
            top_leads = []

    lead_names = list(LEAD_NAMES)
    if exp.lead_names_json:
        try:
            lead_names = json.loads(exp.lead_names_json)
        except json.JSONDecodeError:
            lead_names = list(LEAD_NAMES)

    window_eval: List[int] = []
    if exp.window_evaluated_json:
        try:
            window_eval = json.loads(exp.window_evaluated_json)
        except json.JSONDecodeError:
            window_eval = []

    return AnalysisExplanationResponse(
        id=exp.id,
        analysis_id=pred.id,
        study_id=study.id,
        target_class=exp.target_class,
        heatmap=heatmap_arr.tolist(),
        peak_activation_time_s=exp.peak_activation_time_s,
        peak_sample_index=exp.peak_sample_index,
        window_evaluated=window_eval,
        top_activating_leads=top_leads,
        lead_names=lead_names,
        num_samples=exp.num_samples,
        sampling_rate_hz=exp.sampling_rate_hz,
        model_name=exp.model_name,
        model_version=exp.model_version,
        disclaimer=ANALYSIS_DISCLAIMER,
        created_at_utc=exp.created_at_utc,
    )
