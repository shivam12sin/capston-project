"""
Unit tests for 1D CNN baseline architecture and multi-label evaluation metrics.
"""

import numpy as np
import pytest
import torch

from ml.models.baseline_1dcnn import Baseline1DCNN, Conv1DBlock
from ml.evaluation.metrics import compute_multilabel_metrics, TARGET_CLASSES


# ==========================================
# 1. Model Architecture & Forward Pass Tests
# ==========================================
def test_baseline_1dcnn_initialization():
    """Verify layer setup and parameter count."""
    model = Baseline1DCNN(in_channels=12, num_classes=5, base_filters=32)
    params = model.count_parameters()

    assert params["total"] > 100_000
    assert params["total"] < 300_000
    assert params["total"] == params["trainable"]
    assert model.in_channels == 12
    assert model.num_classes == 5


def test_baseline_1dcnn_forward_shape():
    """Verify forward pass output shape is (B, 5)."""
    model = Baseline1DCNN(in_channels=12, num_classes=5)
    model.eval()

    # Batch of 4, 12 leads, 1000 length
    dummy_input = torch.randn(4, 12, 1000)
    with torch.no_grad():
        out = model(dummy_input)

    assert out.shape == torch.Size([4, 5])
    assert out.dtype == torch.float32


def test_baseline_1dcnn_invalid_input_shape():
    """Verify ValueError is raised if input shape is not (B, 12, L)."""
    model = Baseline1DCNN(in_channels=12, num_classes=5)

    # 8 channels instead of 12
    with pytest.raises(ValueError, match="Expected input shape"):
        model(torch.randn(2, 8, 1000))

    # 2D tensor instead of 3D
    with pytest.raises(ValueError, match="Expected input shape"):
        model(torch.randn(12, 1000))


def test_conv1d_block():
    """Verify Conv1DBlock preserves or pools length correctly."""
    block = Conv1DBlock(in_channels=12, out_channels=32, kernel_size=7, pool_size=2)
    x = torch.randn(2, 12, 1000)
    out = block(x)
    # 1000 // 2 = 500
    assert out.shape == torch.Size([2, 32, 500])


# ==========================================
# 2. Evaluation Metrics Tests
# ==========================================
def test_metrics_perfect_predictions():
    """Verify ROC-AUC = 1.0 and F1 = 1.0 for perfect predictions."""
    y_true = np.array([
        [1, 0, 0, 0, 0],
        [0, 1, 0, 0, 0],
        [0, 0, 1, 0, 0],
        [0, 0, 0, 1, 0],
        [0, 0, 0, 0, 1],
    ])
    y_prob = np.array([
        [0.99, 0.01, 0.01, 0.01, 0.01],
        [0.01, 0.99, 0.01, 0.01, 0.01],
        [0.01, 0.01, 0.99, 0.01, 0.01],
        [0.01, 0.01, 0.01, 0.99, 0.01],
        [0.01, 0.01, 0.01, 0.01, 0.99],
    ])

    metrics = compute_multilabel_metrics(y_true, y_prob, threshold=0.5)

    assert metrics["macro_auc"] == 1.0
    assert metrics["macro_f1"] == 1.0
    for cls_name in TARGET_CLASSES:
        assert metrics["per_class_auc"][cls_name] == 1.0
        assert metrics["per_class_f1"][cls_name] == 1.0


def test_metrics_all_zero_predictions():
    """Verify metrics handle all-zero predictions safely."""
    y_true = np.array([
        [1, 0, 0, 0, 0],
        [0, 1, 0, 0, 0],
        [0, 0, 1, 0, 0],
    ])
    y_prob = np.zeros((3, 5))

    metrics = compute_multilabel_metrics(y_true, y_prob, threshold=0.5)
    assert metrics["macro_f1"] == 0.0
    assert metrics["threshold"] == 0.5
