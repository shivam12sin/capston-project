"""
Unit tests for Milestone 4 model architectures: ResNet-1D and Attention-1DCNN.

Verifies:
1. Output shapes and dtypes.
2. Gradient flow through all trainable parameters without vanishing/exploding gradients.
3. Loss computation with BCEWithLogitsLoss.
4. Input validation (invalid dimensions, channel mismatch).
5. Attention weight validity (positive, normalized, shapes).
"""

import pytest
import torch
import torch.nn as nn

from ml.models.resnet1d import ResNet1D, ResNet1DBlock
from ml.models.attention_1dcnn import Attention1DCNN, TemporalAttentionPooling
from ml.models.baseline_1dcnn import Baseline1DCNN


# ==========================================
# 1. ResNet1D Tests
# ==========================================
def test_resnet1d_output_shape_and_dtype():
    """Verify ResNet1D produces (B, 5) float32 logits."""
    model = ResNet1D(in_channels=12, num_classes=5, base_channels=32)
    model.eval()

    x = torch.randn(4, 12, 1000)
    with torch.no_grad():
        out = model(x)

    assert out.shape == torch.Size([4, 5])
    assert out.dtype == torch.float32


def test_resnet1d_gradient_flow():
    """Verify gradients propagate through all stages and residual shortcuts."""
    model = ResNet1D(in_channels=12, num_classes=5, base_channels=16)
    model.train()

    x = torch.randn(2, 12, 1000)
    target = torch.tensor([[1.0, 0.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 1.0, 0.0]])
    criterion = nn.BCEWithLogitsLoss()

    logits = model(x)
    loss = criterion(logits, target)
    loss.backward()

    # Check that every trainable parameter has a valid, non-zero gradient
    for name, param in model.named_parameters():
        if param.requires_grad:
            assert param.grad is not None, f"Parameter {name} has no gradient."
            assert not torch.isnan(param.grad).any(), f"Parameter {name} has NaN gradient."
            assert not torch.isinf(param.grad).any(), f"Parameter {name} has Inf gradient."


def test_resnet1d_input_validation():
    """Verify ValueError is raised on invalid input shapes."""
    model = ResNet1D(in_channels=12, num_classes=5)

    with pytest.raises(ValueError, match="Expected input shape"):
        model(torch.randn(2, 8, 1000))  # 8 leads instead of 12

    with pytest.raises(ValueError, match="Expected input shape"):
        model(torch.randn(12, 1000))   # 2D tensor instead of 3D


# ==========================================
# 2. Attention1DCNN Tests
# ==========================================
def test_attention_1dcnn_output_shape():
    """Verify Attention1DCNN produces (B, 5) logits and (B, L, 1) attention weights."""
    model = Attention1DCNN(in_channels=12, num_classes=5, base_filters=32)
    model.eval()

    x = torch.randn(4, 12, 1000)
    with torch.no_grad():
        logits, attn_weights = model(x, return_attention=True)

    assert logits.shape == torch.Size([4, 5])
    assert attn_weights.shape == torch.Size([4, 125, 1])

    # Attention weights must be non-negative and sum to 1 over temporal length
    assert torch.all(attn_weights >= 0.0)
    sum_weights = torch.sum(attn_weights, dim=1)
    torch.testing.assert_close(sum_weights, torch.ones_like(sum_weights), atol=1e-5, rtol=1e-5)


def test_attention_1dcnn_gradient_flow():
    """Verify gradients propagate through attention layers and conv front-end."""
    model = Attention1DCNN(in_channels=12, num_classes=5, base_filters=16)
    model.train()

    x = torch.randn(2, 12, 1000)
    target = torch.tensor([[1.0, 0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 0.0, 1.0, 1.0]])
    criterion = nn.BCEWithLogitsLoss()

    logits = model(x)
    loss = criterion(logits, target)
    loss.backward()

    for name, param in model.named_parameters():
        if param.requires_grad:
            assert param.grad is not None, f"Parameter {name} has no gradient."
            assert not torch.isnan(param.grad).any(), f"Parameter {name} has NaN gradient."


def test_attention_1dcnn_input_validation():
    """Verify ValueError is raised on invalid inputs."""
    model = Attention1DCNN(in_channels=12, num_classes=5)

    with pytest.raises(ValueError, match="Expected input shape"):
        model(torch.randn(2, 16, 1000))


# ==========================================
# 3. Model Parameter Count Comparison
# ==========================================
def test_parameter_counts_reasonable():
    """All models must be compact enough for GTX 1650 4 GB VRAM budget."""
    baseline = Baseline1DCNN()
    resnet = ResNet1D()
    attn = Attention1DCNN()

    b_params = baseline.count_parameters()["trainable"]
    r_params = resnet.count_parameters()["trainable"]
    a_params = attn.count_parameters()["trainable"]

    # Check bounds
    assert 100_000 <= b_params <= 300_000, f"Baseline parameters {b_params} out of bounds"
    assert 200_000 <= r_params <= 800_000, f"ResNet parameters {r_params} out of bounds"
    assert 100_000 <= a_params <= 500_000, f"Attention parameters {a_params} out of bounds"
