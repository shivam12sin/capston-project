"""
Compact 1D Residual Network (ResNet-1D) for 12-lead ECG Classification.

Target Output Classes (strictly ordered):
    Index 0: NORM (Normal ECG)
    Index 1: MI   (Myocardial Infarction)
    Index 2: STTC (ST/T Change)
    Index 3: CD   (Conduction Disturbance)
    Index 4: HYP  (Hypertrophy)

Tensor Conventions:
    Input:  (Batch, Channels=12, Length=1000)
    Output: (Batch, NumClasses=5) raw logits (used with nn.BCEWithLogitsLoss)
"""

import torch
import torch.nn as nn
from typing import Dict, List, Optional


class ResNet1DBlock(nn.Module):
    """Basic 1D Residual Block with two Conv1D layers and a skip connection."""

    def __init__(
        self,
        in_channels: int,
        out_channels: int,
        stride: int = 1,
        kernel_size: int = 5,
        dropout_rate: float = 0.0,
    ):
        super().__init__()
        padding = (kernel_size - 1) // 2

        self.conv1 = nn.Conv1d(
            in_channels,
            out_channels,
            kernel_size=kernel_size,
            stride=stride,
            padding=padding,
            bias=False,
        )
        self.bn1 = nn.BatchNorm1d(out_channels)
        self.relu = nn.ReLU(inplace=True)

        self.conv2 = nn.Conv1d(
            out_channels,
            out_channels,
            kernel_size=kernel_size,
            stride=1,
            padding=padding,
            bias=False,
        )
        self.bn2 = nn.BatchNorm1d(out_channels)
        self.dropout = nn.Dropout(dropout_rate) if dropout_rate > 0.0 else nn.Identity()

        if stride != 1 or in_channels != out_channels:
            self.shortcut = nn.Sequential(
                nn.Conv1d(in_channels, out_channels, kernel_size=1, stride=stride, bias=False),
                nn.BatchNorm1d(out_channels),
            )
        else:
            self.shortcut = nn.Identity()

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        residual = self.shortcut(x)

        out = self.conv1(x)
        out = self.bn1(out)
        out = self.relu(out)
        out = self.dropout(out)

        out = self.conv2(out)
        out = self.bn2(out)

        out += residual
        out = self.relu(out)
        return out


class ResNet1D(nn.Module):
    """
    Compact 1D ResNet with 4 residual stages for 100 Hz, 12-lead ECG.
    Designed for memory efficiency on GTX 1650 (4 GB VRAM).
    """

    TARGET_CLASSES = ["NORM", "MI", "STTC", "CD", "HYP"]

    def __init__(
        self,
        in_channels: int = 12,
        num_classes: int = 5,
        base_channels: int = 16,
        layers: Optional[List[int]] = None,
        dropout_rate: float = 0.2,
    ):
        super().__init__()
        if layers is None:
            layers = [2, 2, 2, 2]  # 4 stages, 2 blocks each

        self.in_channels = in_channels
        self.num_classes = num_classes
        self.current_channels = base_channels

        # Stem: Conv1d -> BN -> ReLU -> MaxPool
        self.stem = nn.Sequential(
            nn.Conv1d(
                in_channels,
                base_channels,
                kernel_size=7,
                stride=2,
                padding=3,
                bias=False,
            ),
            nn.BatchNorm1d(base_channels),
            nn.ReLU(inplace=True),
            nn.MaxPool1d(kernel_size=3, stride=2, padding=1),
        )

        # 4 Residual Stages
        self.stage1 = self._make_stage(base_channels, layers[0], stride=1, dropout=dropout_rate)
        self.stage2 = self._make_stage(base_channels * 2, layers[1], stride=2, dropout=dropout_rate)
        self.stage3 = self._make_stage(base_channels * 4, layers[2], stride=2, dropout=dropout_rate)
        self.stage4 = self._make_stage(base_channels * 8, layers[3], stride=2, dropout=dropout_rate)

        # Global average pooling & classifier head
        self.global_pool = nn.AdaptiveAvgPool1d(1)
        final_dim = base_channels * 8
        self.classifier = nn.Sequential(
            nn.Flatten(),
            nn.Dropout(p=dropout_rate),
            nn.Linear(final_dim, 128),
            nn.ReLU(inplace=True),
            nn.Dropout(p=dropout_rate * 0.5),
            nn.Linear(128, num_classes),
        )

    def _make_stage(self, out_channels: int, blocks: int, stride: int = 1, dropout: float = 0.0) -> nn.Sequential:
        stage_blocks = []
        stage_blocks.append(
            ResNet1DBlock(
                self.current_channels,
                out_channels,
                stride=stride,
                dropout_rate=dropout,
            )
        )
        self.current_channels = out_channels
        for _ in range(1, blocks):
            stage_blocks.append(
                ResNet1DBlock(
                    out_channels,
                    out_channels,
                    stride=1,
                    dropout_rate=dropout,
                )
            )
        return nn.Sequential(*stage_blocks)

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

        feat = self.stem(x)
        feat = self.stage1(feat)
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
    model = ResNet1D()
    params = model.count_parameters()
    print(f"ResNet1D initialized successfully.")
    print(f"Parameters: Total = {params['total']:,}, Trainable = {params['trainable']:,}")

    dummy_input = torch.randn(4, 12, 1000)
    out = model(dummy_input)
    print(f"Input: {dummy_input.shape} -> Output: {out.shape}")
    assert out.shape == (4, 5)
    print("Sanity check passed!")
