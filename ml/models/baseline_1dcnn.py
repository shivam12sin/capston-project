"""
Compact 1D Convolutional Neural Network (1D-CNN) Baseline for 12-lead ECG Classification.

Target Output Classes (strictly ordered):
    Index 0: NORM (Normal ECG)
    Index 1: MI   (Myocardial Infarction)
    Index 2: STTC (ST/T Change)
    Index 3: CD   (Conduction Disturbance)
    Index 4: HYP  (Hypertrophy)

Tensor Conventions:
    Input:  (Batch, Channels=12, Length=1000)
    Output: (Batch, NumClasses=5) raw logits (use with nn.BCEWithLogitsLoss)
"""

import torch
import torch.nn as nn
from typing import Dict, Any


class Conv1DBlock(nn.Module):
    """Convolutional block with Conv1D -> BatchNorm1d -> ReLU -> MaxPool1d."""

    def __init__(
        self,
        in_channels: int,
        out_channels: int,
        kernel_size: int,
        pool_size: int = 2,
        dropout_p: float = 0.0,
    ):
        super().__init__()
        padding = (kernel_size - 1) // 2
        self.conv = nn.Conv1d(
            in_channels,
            out_channels,
            kernel_size=kernel_size,
            stride=1,
            padding=padding,
            bias=False,
        )
        self.bn = nn.BatchNorm1d(out_channels)
        self.relu = nn.ReLU(inplace=True)
        self.pool = nn.MaxPool1d(kernel_size=pool_size) if pool_size > 1 else nn.Identity()
        self.dropout = nn.Dropout(p=dropout_p) if dropout_p > 0.0 else nn.Identity()

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.conv(x)
        x = self.bn(x)
        x = self.relu(x)
        x = self.pool(x)
        x = self.dropout(x)
        return x


class Baseline1DCNN(nn.Module):
    """
    Compact 4-stage 1D CNN baseline architecture designed for 100 Hz, 12-lead ECG signals.
    Optimized to fit comfortably within the 4 GB VRAM budget of an NVIDIA GTX 1650.

    Total parameters: ~187k (lightweight, rapid iteration, reproducible).
    """

    TARGET_CLASSES = ["NORM", "MI", "STTC", "CD", "HYP"]

    def __init__(
        self,
        in_channels: int = 12,
        num_classes: int = 5,
        base_filters: int = 32,
        dropout_rate: float = 0.25,
    ):
        super().__init__()
        self.in_channels = in_channels
        self.num_classes = num_classes

        # Feature extractor
        # Input: (B, 12, 1000)
        self.stage1 = Conv1DBlock(in_channels, base_filters, kernel_size=7, pool_size=2)         # -> (B, 32, 500)
        self.stage2 = Conv1DBlock(base_filters, base_filters * 2, kernel_size=5, pool_size=2)    # -> (B, 64, 250)
        self.stage3 = Conv1DBlock(base_filters * 2, base_filters * 4, kernel_size=5, pool_size=2)# -> (B, 128, 125)
        self.stage4 = Conv1DBlock(base_filters * 4, base_filters * 8, kernel_size=3, pool_size=1)# -> (B, 256, 125)

        # Global pooling and representation
        self.global_pool = nn.AdaptiveAvgPool1d(1)  # -> (B, 256, 1)

        # Classifier head
        feature_dim = base_filters * 8
        self.classifier = nn.Sequential(
            nn.Flatten(),
            nn.Dropout(p=dropout_rate),
            nn.Linear(feature_dim, 128),
            nn.ReLU(inplace=True),
            nn.Dropout(p=dropout_rate * 0.8),
            nn.Linear(128, num_classes),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """
        Forward pass.
        Args:
            x: Tensor of shape (Batch, 12, 1000)
        Returns:
            logits: Tensor of shape (Batch, 5)
        """
        if x.dim() != 3 or x.shape[1] != self.in_channels:
            raise ValueError(
                f"Expected input shape (Batch, {self.in_channels}, Length), got {tuple(x.shape)}"
            )

        feat = self.stage1(x)
        feat = self.stage2(feat)
        feat = self.stage3(feat)
        feat = self.stage4(feat)

        pooled = self.global_pool(feat)
        logits = self.classifier(pooled)
        return logits

    def count_parameters(self) -> Dict[str, int]:
        """Return total and trainable parameter counts."""
        total = sum(p.numel() for p in self.parameters())
        trainable = sum(p.numel() for p in self.parameters() if p.requires_grad)
        return {"total": total, "trainable": trainable}


if __name__ == "__main__":
    # Quick sanity check
    model = Baseline1DCNN()
    params = model.count_parameters()
    print(f"Baseline1DCNN initialized successfully.")
    print(f"Parameters: Total = {params['total']:,}, Trainable = {params['trainable']:,}")

    dummy_input = torch.randn(4, 12, 1000)
    out = model(dummy_input)
    print(f"Input shape: {dummy_input.shape} -> Output logits shape: {out.shape}")
    assert out.shape == (4, 5)
    print("Sanity check passed!")
