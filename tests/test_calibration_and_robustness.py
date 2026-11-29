"""
Unit tests for Calibration (ECE) and Noise Robustness modules.
"""

import numpy as np
import pytest
import torch

from ml.evaluation.calibration import compute_binary_ece, evaluate_calibration, TemperatureScaler
from ml.evaluation.robustness import add_gaussian_noise, add_baseline_wander, apply_lead_dropout


# ==========================================
# 1. Calibration Tests
# ==========================================
def test_compute_binary_ece_perfect_calibration():
    """Verify ECE is close to zero for perfectly calibrated predictions."""
    y_true = np.array([0, 0, 1, 1] * 25)  # 50% positive
    y_prob = np.full(100, 0.5)            # 50% predicted confidence

    ece, bin_stats = compute_binary_ece(y_true, y_prob, num_bins=10)
    assert abs(ece) < 1e-5
    assert len(bin_stats) == 10


def test_evaluate_calibration_multilabel():
    """Verify evaluate_calibration runs over all 5 classes and produces valid ECE values in [0, 1]."""
    y_true = np.random.randint(0, 2, size=(200, 5))
    y_prob = np.random.uniform(0.0, 1.0, size=(200, 5))

    calib = evaluate_calibration(y_true, y_prob, num_bins=10)
    assert "macro_ece" in calib
    assert "per_class_ece" in calib
    assert 0.0 <= calib["macro_ece"] <= 1.0
    for cls_name in ["NORM", "MI", "STTC", "CD", "HYP"]:
        assert 0.0 <= calib["per_class_ece"][cls_name] <= 1.0


def test_temperature_scaler():
    """Verify TemperatureScaler fits T > 0 and scales probabilities smoothly."""
    logits = np.random.randn(100, 5) * 5.0  # overconfident logits
    y_true = np.random.randint(0, 2, size=(100, 5))

    scaler = TemperatureScaler()
    t = scaler.fit(logits, y_true)

    assert t > 0.0
    probs = scaler.transform(logits)
    assert probs.shape == logits.shape
    assert np.all(probs >= 0.0) and np.all(probs <= 1.0)


# ==========================================
# 2. Robustness Tests
# ==========================================
def test_noise_perturbations_preserve_shape_and_range():
    """Verify perturbations preserve signal shape and do not introduce NaNs/Infs."""
    raw = np.random.randn(10, 12, 1000).astype(np.float32)

    # Gaussian noise
    noisy = add_gaussian_noise(raw, std_mv=0.1)
    assert noisy.shape == raw.shape
    assert not np.isnan(noisy).any()

    # Baseline wander
    wandered = add_baseline_wander(raw, amplitude_mv=0.2, freq_hz=0.33)
    assert wandered.shape == raw.shape
    assert not np.isnan(wandered).any()

    # Lead dropout
    dropped = apply_lead_dropout(raw, num_dropped_leads=2)
    assert dropped.shape == raw.shape
    # Check that at least some leads are zeroed out
    assert np.any(dropped == 0.0)
