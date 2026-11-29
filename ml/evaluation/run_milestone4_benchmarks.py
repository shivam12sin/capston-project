"""
Consolidated Milestone 4 Benchmark Runner:
1. Model Comparison across Baseline 1D CNN, ResNet-1D, and Attention-1DCNN.
2. Calibration evaluation (Macro-ECE and post-hoc temperature scaling).
3. Controlled Noise Robustness evaluation (Gaussian noise, baseline wander, lead dropout).
4. Temporal Grad-CAM generation and validation.

All evaluations are conducted strictly on Validation data (Fold 9).
Test Fold 10 is strictly preserved and untouched.
"""

import json
import os
import sys
import numpy as np
import torch
import torch.nn as nn

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from ml.models.baseline_1dcnn import Baseline1DCNN
from ml.models.resnet1d import ResNet1D
from ml.models.attention_1dcnn import Attention1DCNN
from ml.evaluation.metrics import compute_multilabel_metrics, TARGET_CLASSES
from ml.evaluation.calibration import evaluate_calibration, TemperatureScaler
from ml.evaluation.robustness import evaluate_robustness
from ml.explainability.gradcam import GradCAM1D


def load_model(model_cls, ckpt_path, device, **kwargs):
    model = model_cls(in_channels=12, num_classes=5, **kwargs)
    state = torch.load(ckpt_path, map_location=device, weights_only=False)
    model.load_state_dict(state["model_state_dict"])
    model.to(device)
    model.eval()
    return model


def run_benchmarks():
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Running Milestone 4 benchmarks on device: {device}")

    # Load cached validation data (Fold 9)
    val_cache_path = os.path.abspath("data/processed/ptbxl_val_cache.pt")
    val_data = torch.load(val_cache_path, weights_only=False)
    val_signals = val_data["signals"]  # (2183, 12, 1000)
    val_targets = val_data["targets"]  # (2183, 5)
    y_true = val_targets.numpy()

    # Model definitions
    models_info = {
        "Baseline 1D CNN": {
            "class": Baseline1DCNN,
            "ckpt": "checkpoints/baseline_1dcnn_best.pt",
            "kwargs": {"base_filters": 32, "dropout_rate": 0.25},
        },
        "ResNet-1D": {
            "class": ResNet1D,
            "ckpt": "checkpoints/resnet_best.pt",
            "kwargs": {"base_channels": 16, "dropout_rate": 0.25},
        },
        "Attention-1DCNN": {
            "class": Attention1DCNN,
            "ckpt": "checkpoints/attention_best.pt",
            "kwargs": {"base_filters": 32, "dropout_rate": 0.25},
        },
    }

    # ====================================================
    # 1. Model Comparison & Calibration
    # ====================================================
    comparison_results = {}
    calibration_results = {}
    loaded_models = {}

    val_tensor = val_signals.to(device)

    for name, info in models_info.items():
        print(f"\nEvaluating {name}...")
        model = load_model(info["class"], info["ckpt"], device, **info["kwargs"])
        loaded_models[name] = model

        params = model.count_parameters()

        with torch.no_grad():
            logits = model(val_tensor)
            probs = torch.sigmoid(logits).cpu().numpy()
            logits_np = logits.cpu().numpy()

        metrics = compute_multilabel_metrics(y_true, probs, threshold=0.5)

        # Uncalibrated ECE
        calib_before = evaluate_calibration(y_true, probs, num_bins=10)

        # Temperature Scaling (fitted strictly on Val Fold 9)
        scaler = TemperatureScaler()
        t_opt = scaler.fit(logits_np, y_true)
        calibrated_probs = scaler.transform(logits_np)
        calib_after = evaluate_calibration(y_true, calibrated_probs, num_bins=10)

        comparison_results[name] = {
            "trainable_parameters": params["trainable"],
            "val_macro_auc": metrics["macro_auc"],
            "val_macro_f1": metrics["macro_f1"],
            "val_micro_f1": metrics["micro_f1"],
            "per_class_auc": metrics["per_class_auc"],
            "per_class_f1": metrics["per_class_f1"],
            "optimal_temperature": t_opt,
            "uncalibrated_ece": calib_before["macro_ece"],
            "calibrated_ece": calib_after["macro_ece"],
        }

        calibration_results[name] = {
            "uncalibrated": calib_before,
            "calibrated": calib_after,
            "optimal_temperature": t_opt,
        }

        print(f"  Trainable Parameters: {params['trainable']:,}")
        print(f"  Val Macro-AUC: {metrics['macro_auc']:.4f}")
        print(f"  Val Macro-F1:  {metrics['macro_f1']:.4f}")
        print(f"  ECE (before/after temp scaling): {calib_before['macro_ece']:.4f} -> {calib_after['macro_ece']:.4f} (T={t_opt:.3f})")

    # ====================================================
    # 2. Noise Robustness Stress-Testing
    # ====================================================
    print("\nRunning controlled noise robustness experiments on validation set...")
    robustness_results = {}
    for name, model in loaded_models.items():
        print(f"  Testing robustness of {name}...")
        rob = evaluate_robustness(model, val_signals, val_targets, device=device)
        robustness_results[name] = rob

    # ====================================================
    # 3. Temporal Grad-CAM Generation & Verification
    # ====================================================
    print("\nGenerating Temporal Grad-CAM explanations...")
    baseline_model = loaded_models["Baseline 1D CNN"]
    explainer = GradCAM1D(baseline_model, target_layer=baseline_model.stage4.conv)

    # Select sample record from validation set (e.g. index 0)
    sample_signal = val_signals[0]
    sample_id = val_data["ecg_ids"][0]
    sample_target = val_targets[0].numpy().tolist()

    explanation = explainer.explain_record(sample_signal)
    explainer.remove_hooks()

    gradcam_output = {
        "ecg_id": sample_id,
        "ground_truth_target": sample_target,
        "explanations": explanation["heatmaps"],
        "disclaimer": explanation["disclaimer"],
    }
    print(f"  Generated Grad-CAM for ECG ID {sample_id} across all 5 classes.")

    # Save reports
    os.makedirs("reports", exist_ok=True)
    with open("reports/model_comparison.json", "w") as f:
        json.dump(comparison_results, f, indent=2)

    with open("reports/calibration_benchmarks.json", "w") as f:
        json.dump(calibration_results, f, indent=2)

    with open("reports/robustness_benchmarks.json", "w") as f:
        json.dump(robustness_results, f, indent=2)

    with open("reports/gradcam_sample.json", "w") as f:
        json.dump(gradcam_output, f, indent=2)

    print("\nAll Milestone 4 reports successfully written to reports/")


if __name__ == "__main__":
    run_benchmarks()
