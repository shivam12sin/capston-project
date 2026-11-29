"""
Noise Robustness and Stress-Testing for 12-lead ECG Models.

Perturbations simulated:
1. Additive White Gaussian Noise (AWGN): Simulates high-frequency thermal and EMG artifacts.
2. Baseline Wander: Simulates low-frequency patient respiration (0.2–0.5 Hz sinusoidal drift).
3. Random Lead Dropout: Simulates poor electrode contact / lead detachment.

All evaluations are conducted on Validation data (Fold 9).
Test data (Fold 10) is strictly preserved and untouched.
"""

import math
import numpy as np
import torch
import torch.nn as nn
from typing import Dict, List, Optional, Tuple

from ml.evaluation.metrics import compute_multilabel_metrics, TARGET_CLASSES


def add_gaussian_noise(
    signal: np.ndarray,
    std: float = 0.1,
    seed: int = 42,
    std_mv: Optional[float] = None,
) -> np.ndarray:
    """
    Add zero-mean Gaussian noise to z-score normalized ECG signals.

    NOTE ON UNITS: Perturbations are applied directly to post-normalized signal tensors.
    The parameter represents dimensionless normalized standard deviation units (sigma_norm),
    NOT physical millivolts (mV). Do not infer clinical robustness from synthetic tests alone.

    Args:
        signal: ECG signal array of shape (..., 12, Length) (post-normalization).
        std: Standard deviation of noise in normalized units (default: 0.1).
        seed: Random seed for reproducibility.
        std_mv: Deprecated alias for std (maintained for backwards compatibility).
    """
    scale = std_mv if std_mv is not None else std
    rng = np.random.default_rng(seed)
    noise = rng.normal(loc=0.0, scale=scale, size=signal.shape).astype(signal.dtype)
    return signal + noise


def add_baseline_wander(
    signal: np.ndarray,
    amplitude: float = 0.2,
    freq_hz: float = 0.33,
    fs: float = 100.0,
    amplitude_mv: Optional[float] = None,
) -> np.ndarray:
    """
    Add low-frequency sinusoidal baseline wander drift to post-normalized ECG signals.

    NOTE ON UNITS: Drift is applied directly to z-score normalized signal tensors.
    The amplitude represents normalized signal units (A_norm), NOT physical millivolts (mV).

    Args:
        signal: ECG array of shape (..., 12, Length) (post-normalization).
        amplitude: Amplitude of sinusoidal drift in normalized units.
        freq_hz: Respiration drift frequency in Hz (typically 0.2–0.5 Hz).
        fs: Sampling frequency in Hz (100 Hz).
        amplitude_mv: Deprecated alias for amplitude.
    """
    amp = amplitude_mv if amplitude_mv is not None else amplitude
    length = signal.shape[-1]
    t = np.arange(length) / fs
    drift = amp * np.sin(2 * np.pi * freq_hz * t).astype(signal.dtype)

    # Broadcast drift across leads and batch
    return signal + drift


def apply_lead_dropout(signal: np.ndarray, num_dropped_leads: int = 2, seed: int = 42) -> np.ndarray:
    """
    Simulate loose electrode contact by setting randomly selected leads to zero.
    """
    corrupted = signal.copy()
    rng = np.random.default_rng(seed)

    if corrupted.ndim == 3:  # (B, 12, L)
        b_size = corrupted.shape[0]
        for b in range(b_size):
            leads = rng.choice(12, size=num_dropped_leads, replace=False)
            corrupted[b, leads, :] = 0.0
    elif corrupted.ndim == 2:  # (12, L)
        leads = rng.choice(12, size=num_dropped_leads, replace=False)
        corrupted[leads, :] = 0.0

    return corrupted


@torch.no_grad()
def evaluate_robustness(
    model: nn.Module,
    val_signals: torch.Tensor,
    val_targets: torch.Tensor,
    device: torch.device,
    noise_stds: Optional[List[float]] = None,
    wander_amps: Optional[List[float]] = None,
) -> Dict[str, any]:
    """
    Run comprehensive robustness benchmarks across multiple noise profiles.
    """
    if noise_stds is None:
        noise_stds = [0.05, 0.10, 0.20, 0.40]
    if wander_amps is None:
        wander_amps = [0.10, 0.25, 0.50]

    model.eval()
    model.to(device)

    # 1. Clean Baseline Performance
    clean_signals = val_signals.to(device)
    clean_targets_np = val_targets.numpy()

    clean_probs = torch.sigmoid(model(clean_signals)).cpu().numpy()
    clean_metrics = compute_multilabel_metrics(clean_targets_np, clean_probs, threshold=0.5)

    results = {
        "clean": {
            "macro_auc": clean_metrics["macro_auc"],
            "macro_f1": clean_metrics["macro_f1"],
            "per_class_auc": clean_metrics["per_class_auc"],
        },
        "gaussian_noise": {},
        "baseline_wander": {},
        "lead_dropout": {},
    }

    raw_val_np = val_signals.numpy()

    # 2. Gaussian Noise Evaluation
    for std in noise_stds:
        noisy_np = add_gaussian_noise(raw_val_np, std_mv=std, seed=42)
        noisy_tensor = torch.from_numpy(noisy_np).to(device)
        probs = torch.sigmoid(model(noisy_tensor)).cpu().numpy()
        m = compute_multilabel_metrics(clean_targets_np, probs, threshold=0.5)
        results["gaussian_noise"][f"std_{std:.2f}mV"] = {
            "macro_auc": m["macro_auc"],
            "macro_f1": m["macro_f1"],
            "auc_delta": m["macro_auc"] - clean_metrics["macro_auc"],
        }

    # 3. Baseline Wander Evaluation
    for amp in wander_amps:
        wander_np = add_baseline_wander(raw_val_np, amplitude_mv=amp)
        wander_tensor = torch.from_numpy(wander_np).to(device)
        probs = torch.sigmoid(model(wander_tensor)).cpu().numpy()
        m = compute_multilabel_metrics(clean_targets_np, probs, threshold=0.5)
        results["baseline_wander"][f"amp_{amp:.2f}mV"] = {
            "macro_auc": m["macro_auc"],
            "macro_f1": m["macro_f1"],
            "auc_delta": m["macro_auc"] - clean_metrics["macro_auc"],
        }

    # 4. Lead Dropout Evaluation
    for n_leads in [1, 2, 4]:
        dropped_np = apply_lead_dropout(raw_val_np, num_dropped_leads=n_leads, seed=42)
        dropped_tensor = torch.from_numpy(dropped_np).to(device)
        probs = torch.sigmoid(model(dropped_tensor)).cpu().numpy()
        m = compute_multilabel_metrics(clean_targets_np, probs, threshold=0.5)
        results["lead_dropout"][f"{n_leads}_leads"] = {
            "macro_auc": m["macro_auc"],
            "macro_f1": m["macro_f1"],
            "auc_delta": m["macro_auc"] - clean_metrics["macro_auc"],
        }

    return results
