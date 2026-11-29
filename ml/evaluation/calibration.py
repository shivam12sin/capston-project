"""
Multi-label Model Calibration and Reliability Analysis for 12-lead ECG.

Includes:
1. Expected Calibration Error (ECE) computation per class and macro-average.
2. Reliability diagram data extraction (binned confidence vs empirical accuracy).
3. Post-hoc Temperature Scaling fitted strictly on Validation data (Fold 9).
"""

import numpy as np
import torch
import torch.nn as nn
from scipy.optimize import minimize
from typing import Dict, List, Optional, Tuple

TARGET_CLASSES = ["NORM", "MI", "STTC", "CD", "HYP"]


def compute_binary_ece(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    num_bins: int = 10,
) -> Tuple[float, List[Dict[str, float]]]:
    """
    Compute binary Expected Calibration Error (ECE) and bin statistics for a single class.

    Args:
        y_true: Binary ground truth array of shape (N,) with values in {0, 1}.
        y_prob: Predicted probability array of shape (N,) with values in [0, 1].
        num_bins: Number of equal-width probability bins (default 10).

    Returns:
        ece: Scalar Expected Calibration Error.
        bin_stats: List of dicts with bin-level metrics (confidence, accuracy, count).
    """
    bin_boundaries = np.linspace(0.0, 1.0, num_bins + 1)
    n_samples = len(y_true)
    ece = 0.0
    bin_stats = []

    for m in range(num_bins):
        low, high = bin_boundaries[m], bin_boundaries[m + 1]
        if m == num_bins - 1:
            in_bin = (y_prob >= low) & (y_prob <= high)
        else:
            in_bin = (y_prob >= low) & (y_prob < high)

        count = int(np.sum(in_bin))
        if count > 0:
            bin_acc = float(np.mean(y_true[in_bin]))
            bin_conf = float(np.mean(y_prob[in_bin]))
            weight = count / n_samples
            ece += weight * abs(bin_acc - bin_conf)
            bin_stats.append({
                "bin_idx": m,
                "range": [float(low), float(high)],
                "count": count,
                "confidence": bin_conf,
                "accuracy": bin_acc,
            })
        else:
            bin_stats.append({
                "bin_idx": m,
                "range": [float(low), float(high)],
                "count": 0,
                "confidence": float((low + high) / 2.0),
                "accuracy": 0.0,
            })

    return float(ece), bin_stats


def evaluate_calibration(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    num_bins: int = 10,
    class_names: Optional[List[str]] = None,
) -> Dict[str, any]:
    """
    Compute multi-label calibration metrics across all classes.

    Args:
        y_true: Binary ground truth matrix of shape (N, C).
        y_prob: Predicted probabilities matrix of shape (N, C).
        num_bins: Number of bins per class.
        class_names: List of class names of length C.

    Returns:
        Dict with macro_ece, per_class_ece, and per_class_reliability.
    """
    if class_names is None:
        class_names = TARGET_CLASSES

    num_classes = len(class_names)
    per_class_ece = {}
    per_class_bins = {}
    valid_eces = []

    for c_idx, c_name in enumerate(class_names):
        ece_c, bins_c = compute_binary_ece(y_true[:, c_idx], y_prob[:, c_idx], num_bins=num_bins)
        per_class_ece[c_name] = ece_c
        per_class_bins[c_name] = bins_c
        valid_eces.append(ece_c)

    macro_ece = float(np.mean(valid_eces)) if valid_eces else 0.0

    return {
        "macro_ece": macro_ece,
        "per_class_ece": per_class_ece,
        "per_class_reliability": per_class_bins,
        "num_bins": num_bins,
    }


class TemperatureScaler:
    """
    Post-hoc temperature scaling for multi-label binary logits.
    Learns a temperature T > 0 by minimizing BCE on validation data.
    """

    def __init__(self):
        self.temperature = 1.0

    def fit(self, logits: np.ndarray, y_true: np.ndarray) -> float:
        """
        Fit temperature parameter T on validation logits and targets.

        Args:
            logits: Logits matrix of shape (N, C).
            y_true: Binary targets matrix of shape (N, C).

        Returns:
            optimal_temperature: Scalar float T > 0.
        """
        def bce_loss(t):
            temp = max(t[0], 1e-3)
            scaled_logits = logits / temp
            # Stable BCE with logits computation
            p = 1.0 / (1.0 + np.exp(-np.clip(scaled_logits, -30.0, 30.0)))
            eps = 1e-7
            p = np.clip(p, eps, 1.0 - eps)
            loss = -np.mean(y_true * np.log(p) + (1.0 - y_true) * np.log(1.0 - p))
            return loss

        res = minimize(bce_loss, x0=[1.0], bounds=[(0.05, 10.0)], method="L-BFGS-B")
        self.temperature = float(res.x[0])
        return self.temperature

    def transform(self, logits: np.ndarray) -> np.ndarray:
        """Scale logits and return calibrated probabilities."""
        scaled_logits = logits / self.temperature
        probs = 1.0 / (1.0 + np.exp(-np.clip(scaled_logits, -30.0, 30.0)))
        return probs
