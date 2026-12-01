"""ECG Inference and Grad-CAM Explainability routes."""

from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, status

from backend.config import MODEL_NAME, SAMPLING_RATE_HZ
from backend.schemas import ExplainRequest, ExplainResponse, PredictRequest, PredictResponse
from backend.services.model_service import model_service

router = APIRouter()


@router.post("/predict", response_model=PredictResponse, tags=["Inference"])
def predict(request: PredictRequest):
    """Run multi-label inference on a 12-lead ECG signal or supported record ID."""
    try:
        raw_probs, cal_probs, preds, latency, resolved_id = model_service.predict(
            raw_signal=request.signal,
            record_id=request.record_id,
            apply_calibration=request.apply_calibration,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Inference error: {str(e)}",
        )

    return PredictResponse(
        record_id=resolved_id,
        raw_probabilities=raw_probs,
        calibrated_probabilities=cal_probs,
        predictions=preds,
        decision_threshold=model_service.threshold,
        latency_ms=round(latency, 2),
        timestamp_utc=datetime.now(timezone.utc).isoformat(),
        model_name=MODEL_NAME,
        disclaimer="Research and educational prototype only. Not for clinical use.",
    )


@router.post("/explain", response_model=ExplainResponse, tags=["Explainability"])
def explain(request: ExplainRequest):
    """Generate class-specific 1D temporal Grad-CAM heatmap."""
    try:
        heatmap, peak_time_s, summary, resolved_id = model_service.explain(
            raw_signal=request.signal,
            record_id=request.record_id,
            target_class=request.target_class,
        )
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Grad-CAM generation error: {str(e)}",
        )

    return ExplainResponse(
        record_id=resolved_id,
        target_class=request.target_class,
        heatmap=heatmap,
        sampling_rate_hz=SAMPLING_RATE_HZ,
        peak_activation_time_s=peak_time_s,
        top_lead_summary=summary,
        disclaimer="Temporal Grad-CAM highlights model feature activation density; it does NOT constitute clinical validation or medical diagnosis.",
    )
