"""
Unit tests for Temporal Grad-CAM explainability module.
"""

import numpy as np
import pytest
import torch

from ml.models.baseline_1dcnn import Baseline1DCNN
from ml.explainability.gradcam import GradCAM1D, TARGET_CLASSES


def test_gradcam_output_shape_and_range():
    """Verify Grad-CAM produces 1,000-sample heatmap in range [0, 1]."""
    model = Baseline1DCNN(in_channels=12, num_classes=5)
    model.eval()

    # Target the last conv layer: model.stage4.conv
    cam_explainer = GradCAM1D(model, target_layer=model.stage4.conv)

    dummy_signal = torch.randn(1, 12, 1000)
    heatmap = cam_explainer.generate_cam(dummy_signal, target_class_idx=0, target_length=1000)

    assert isinstance(heatmap, np.ndarray)
    assert heatmap.shape == (1000,)
    assert not np.isnan(heatmap).any()
    assert not np.isinf(heatmap).any()
    assert np.min(heatmap) >= 0.0
    assert np.max(heatmap) <= 1.0

    cam_explainer.remove_hooks()


def test_gradcam_class_specific_differentiation():
    """Verify different classes produce distinct activation heatmaps."""
    model = Baseline1DCNN(in_channels=12, num_classes=5)
    model.eval()

    cam_explainer = GradCAM1D(model, target_layer=model.stage4.conv)
    dummy_signal = torch.randn(1, 12, 1000)

    cam_norm = cam_explainer.generate_cam(dummy_signal, target_class_idx=0)
    cam_mi = cam_explainer.generate_cam(dummy_signal, target_class_idx=1)

    # They should not be strictly identical
    assert not np.allclose(cam_norm, cam_mi, atol=1e-4)

    cam_explainer.remove_hooks()


def test_gradcam_explain_record():
    """Verify explain_record generates all 5 superclasses and disclaimer."""
    model = Baseline1DCNN(in_channels=12, num_classes=5)
    cam_explainer = GradCAM1D(model, target_layer=model.stage4.conv)

    dummy_signal = torch.randn(12, 1000)
    result = cam_explainer.explain_record(dummy_signal)

    assert "heatmaps" in result
    assert "disclaimer" in result
    assert len(result["heatmaps"]) == 5
    for c_name in TARGET_CLASSES:
        assert c_name in result["heatmaps"]
        assert len(result["heatmaps"][c_name]) == 1000

    cam_explainer.remove_hooks()
