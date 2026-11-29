"""
Model Inference and Explainability Service.
"""

import os
import json
import time
from typing import Dict, Any, List, Tuple, Optional
import numpy as np
import torch

from ml.models.baseline_1dcnn import Baseline1DCNN
from ml.explainability.gradcam import GradCAM1D
from ml.data_pipeline.dataset import load_norm_stats
from backend.config import (
    CHECKPOINT_PATH,
    MODEL_NAME,
    TEMPERATURE,
    DECISION_THRESHOLD,
    TARGET_LABELS,
    LEAD_NAMES,
    NUM_LEADS,
    SAMPLING_RATE_HZ,
    EXPECTED_SIGNAL_LENGTH,
    PROJECT_ROOT,
)


class ModelService:
    """
    Manages model loading, signal preprocessing, inference, and Grad-CAM explainability.
    """

    def __init__(self, checkpoint_path: str = CHECKPOINT_PATH):
        self.checkpoint_path = checkpoint_path
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.model: Optional[Baseline1DCNN] = None
        self.model_loaded = False
        self.temperature = TEMPERATURE
        self.threshold = DECISION_THRESHOLD
        self.norm_means, self.norm_stds = load_norm_stats()
        self._load_model()
        self._demo_records: Optional[List[Dict[str, Any]]] = None

    def _load_model(self):
        """Load model architecture and checkpoint weights."""
        if not os.path.exists(self.checkpoint_path):
            raise FileNotFoundError(f"Checkpoint not found at: {self.checkpoint_path}")

        model = Baseline1DCNN(in_channels=NUM_LEADS, num_classes=len(TARGET_LABELS))
        checkpoint = torch.load(self.checkpoint_path, map_location=self.device, weights_only=False)
        state_dict = checkpoint.get("model_state_dict", checkpoint)
        model.load_state_dict(state_dict)
        model.to(self.device)
        model.eval()

        self.model = model
        self.model_loaded = True

    def validate_and_preprocess_signal(self, raw_signal: List[List[float]]) -> torch.Tensor:
        """
        Validate signal dimensions, finiteness, and transpose to (1, 12, 1000).
        Applies lead-wise dataset z-score normalization using parameters fitted strictly
        on Folds 1-8 (norm_stats.json), identical to training.
        """
        arr = np.array(raw_signal, dtype=np.float32)

        if not np.isfinite(arr).all():
            raise ValueError("Input signal contains NaN or Infinite values.")

        # Check and handle orientation: (12, 1000) vs (1000, 12)
        if arr.shape == (NUM_LEADS, EXPECTED_SIGNAL_LENGTH):
            signal_12x1000 = arr
        elif arr.shape == (EXPECTED_SIGNAL_LENGTH, NUM_LEADS):
            signal_12x1000 = arr.T
        else:
            raise ValueError(
                f"Invalid signal shape: {arr.shape}. Expected (12, {EXPECTED_SIGNAL_LENGTH}) or ({EXPECTED_SIGNAL_LENGTH}, 12)."
            )

        # Apply exact lead-wise dataset z-score normalization matching training
        normalized = (signal_12x1000 - self.norm_means) / (self.norm_stds + 1e-6)

        tensor = torch.from_numpy(normalized).unsqueeze(0).to(self.device)  # (1, 12, 1000)
        return tensor

    def get_record_by_id(self, record_id: str) -> Optional[Dict[str, Any]]:
        """
        Safely look up a pre-approved demo record by ID without arbitrary filesystem access.
        """
        records = self.get_demo_records()
        target = str(record_id).strip().lower()
        for rec in records:
            if str(rec.get("record_id", "")).strip().lower() == target:
                return rec
            if str(rec.get("ptbxl_ecg_id", "")).strip().lower() == target:
                return rec
        return None

    def predict(
        self,
        raw_signal: Optional[List[List[float]]] = None,
        record_id: Optional[str] = None,
        apply_calibration: bool = True,
    ) -> Tuple[Dict[str, float], Dict[str, float], Dict[str, bool], float, str]:
        """
        Run inference on a 12-lead ECG signal or supported record ID.
        
        Returns:
            raw_probs, calibrated_probs, predictions, latency_ms, resolved_record_id
        """
        if not self.model_loaded or self.model is None:
            raise RuntimeError("Model is not loaded.")

        resolved_id = record_id or "CUSTOM-RECORD"
        if raw_signal is None:
            if not record_id:
                raise ValueError("Either 'signal' (12-lead waveform) or a supported 'record_id' must be provided.")
            rec = self.get_record_by_id(record_id)
            if not rec:
                raise ValueError(
                    f"Record ID '{record_id}' not found in supported records. Please supply signal data or a valid ID."
                )
            raw_signal = rec["waveform"]
            resolved_id = rec.get("record_id", record_id)

        tensor = self.validate_and_preprocess_signal(raw_signal)

        self.model.eval()
        t0 = time.perf_counter()
        with torch.inference_mode():
            logits = self.model(tensor)  # (1, 5)
            raw_probs_tensor = torch.sigmoid(logits)
            calibrated_probs_tensor = torch.sigmoid(logits / self.temperature)
        t1 = time.perf_counter()
        latency_ms = (t1 - t0) * 1000.0

        raw_probs_list = raw_probs_tensor.squeeze(0).cpu().numpy().tolist()
        cal_probs_list = calibrated_probs_tensor.squeeze(0).cpu().numpy().tolist()

        active_probs = cal_probs_list if apply_calibration else raw_probs_list

        raw_dict = {TARGET_LABELS[i]: float(raw_probs_list[i]) for i in range(len(TARGET_LABELS))}
        cal_dict = {TARGET_LABELS[i]: float(cal_probs_list[i]) for i in range(len(TARGET_LABELS))}
        pred_dict = {TARGET_LABELS[i]: bool(active_probs[i] >= self.threshold) for i in range(len(TARGET_LABELS))}

        return raw_dict, cal_dict, pred_dict, latency_ms, resolved_id

    def explain(
        self,
        raw_signal: Optional[List[List[float]]] = None,
        record_id: Optional[str] = None,
        target_class: str = "MI",
    ) -> Tuple[List[float], float, Dict[str, Any], str]:
        """
        Generate class-specific 1D temporal Grad-CAM heatmap and lead activation summary.
        
        Returns:
            heatmap_list, peak_time_s, top_lead_summary, resolved_record_id
        """
        if not self.model_loaded or self.model is None:
            raise RuntimeError("Model is not loaded.")

        if target_class not in TARGET_LABELS:
            raise ValueError(f"Unknown target class: {target_class}. Must be one of {TARGET_LABELS}.")

        resolved_id = record_id or "CUSTOM-RECORD"
        if raw_signal is None:
            if not record_id:
                raise ValueError("Either 'signal' or a supported 'record_id' must be provided.")
            rec = self.get_record_by_id(record_id)
            if not rec:
                raise ValueError(
                    f"Record ID '{record_id}' not found in supported records. Please supply signal data or a valid ID."
                )
            raw_signal = rec["waveform"]
            resolved_id = rec.get("record_id", record_id)

        class_idx = TARGET_LABELS.index(target_class)
        tensor = self.validate_and_preprocess_signal(raw_signal)

        self.model.eval()
        explainer = GradCAM1D(self.model, target_layer=self.model.stage4.conv)
        try:
            heatmap = explainer.generate_cam(tensor, target_class_idx=class_idx, target_length=EXPECTED_SIGNAL_LENGTH)
        finally:
            explainer.remove_hooks()

        peak_idx = int(np.argmax(heatmap))
        peak_time_s = round(peak_idx / float(SAMPLING_RATE_HZ), 3)

        # Compute lead-wise energy near the peak activation (±50 samples / 0.5s)
        start_w = max(0, peak_idx - 50)
        end_w = min(EXPECTED_SIGNAL_LENGTH, peak_idx + 50)
        signal_np = tensor.squeeze(0).cpu().numpy()  # (12, 1000)
        lead_energies = np.mean(np.square(signal_np[:, start_w:end_w]), axis=1)

        ranked_lead_indices = np.argsort(lead_energies)[::-1]
        top_leads = [
            {"lead": LEAD_NAMES[idx], "energy_score": float(round(lead_energies[idx], 4))}
            for idx in ranked_lead_indices[:4]
        ]

        summary = {
            "top_activating_leads": top_leads,
            "peak_sample_index": peak_idx,
            "window_evaluated": [start_w, end_w],
        }

        return heatmap.tolist(), peak_time_s, summary, resolved_id

    def get_demo_records(self) -> List[Dict[str, Any]]:
        """Load and cache demo records for evaluation and frontend testing."""
        if self._demo_records is not None:
            return self._demo_records

        demo_path = os.path.join(PROJECT_ROOT, "data", "demo_records.json")
        if os.path.exists(demo_path):
            with open(demo_path, "r") as f:
                self._demo_records = json.load(f)
                return self._demo_records
        return []
