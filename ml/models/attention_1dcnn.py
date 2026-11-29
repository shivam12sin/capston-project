"""
Attention-based 1D CNN (Attention-1DCNN) for 12-lead ECG Classification.

Target Output Classes (strictly ordered):
    Index 0: NORM (Normal ECG)
    Index 1: MI   (Myocardial Infarction)
    Index 2: STTC (ST/T Change)
    Index 3: CD   (Conduction Disturbance)
    Index 4: HYP  (Hypertrophy)

Architecture:
    1. Convolutional Front-End: 3-stage Conv1D with BatchNorm and MaxPool.
    2. Multi-Head Self-Attention (MHSA): Captures global temporal dependencies across time-steps.
    3. Temporal Attention Pooling: Computes learned importance weights over time-steps.
    4. Classification Head: Linear layers producing 5 raw logits.
"""

import math
import torch
import torch.nn as nn
from typing import Dict, Tuple


class TemporalAttentionPooling(nn.Module):
    """
    Computes a learned attention distribution over the time dimension:
        e_t = w^T tanh(W h_t + b)
        alpha_t = softmax(e_t)
        context = sum_t alpha_t h_t
    """

    def __init__(self, embed_dim: int, hidden_dim: int = 64):
        super().__init__()
        self.proj = nn.Sequential(
            nn.Linear(embed_dim, hidden_dim),
            nn.Tanh(),
            nn.Linear(hidden_dim, 1, bias=False),
        )

    def forward(self, x: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor]:
        """
        Args:
            x: Tensor of shape (Batch, Length, EmbedDim)
        Returns:
            context: Tensor of shape (Batch, EmbedDim)
            weights: Tensor of shape (Batch, Length, 1)
        """
        # score shape: (Batch, Length, 1)
        score = self.proj(x)
        weights = torch.softmax(score, dim=1)
        context = torch.sum(x * weights, dim=1)  # (Batch, EmbedDim)
        return context, weights


class Attention1DCNN(nn.Module):
    """
    Attention-augmented 1D CNN for 100 Hz, 12-lead ECG.
    Combines localized convolutional receptive fields with multi-head self-attention
    and temporal attention pooling.
    """

    TARGET_CLASSES = ["NORM", "MI", "STTC", "CD", "HYP"]

    def __init__(
        self,
        in_channels: int = 12,
        num_classes: int = 5,
        base_filters: int = 32,
        num_heads: int = 4,
        dropout_rate: float = 0.25,
    ):
        super().__init__()
        self.in_channels = in_channels
        self.num_classes = num_classes

        # 1. Convolutional Feature Extractor
        # (B, 12, 1000) -> (B, 32, 500)
        self.conv_stage1 = nn.Sequential(
            nn.Conv1d(in_channels, base_filters, kernel_size=7, stride=1, padding=3, bias=False),
            nn.BatchNorm1d(base_filters),
            nn.ReLU(inplace=True),
            nn.MaxPool1d(2),
        )
        # (B, 32, 500) -> (B, 64, 250)
        self.conv_stage2 = nn.Sequential(
            nn.Conv1d(base_filters, base_filters * 2, kernel_size=5, stride=1, padding=2, bias=False),
            nn.BatchNorm1d(base_filters * 2),
            nn.ReLU(inplace=True),
            nn.MaxPool1d(2),
        )
        # (B, 64, 250) -> (B, 128, 125)
        self.conv_stage3 = nn.Sequential(
            nn.Conv1d(base_filters * 2, base_filters * 4, kernel_size=3, stride=1, padding=1, bias=False),
            nn.BatchNorm1d(base_filters * 4),
            nn.ReLU(inplace=True),
            nn.MaxPool1d(2),
        )

        embed_dim = base_filters * 4  # 128

        # 2. Multi-Head Self-Attention over sequence length (125 time steps)
        self.norm_before_attn = nn.LayerNorm(embed_dim)
        self.self_attn = nn.MultiheadAttention(
            embed_dim=embed_dim,
            num_heads=num_heads,
            dropout=dropout_rate,
            batch_first=True,
        )
        self.norm_after_attn = nn.LayerNorm(embed_dim)

        # 3. Temporal Attention Pooling
        self.temporal_pool = TemporalAttentionPooling(embed_dim=embed_dim, hidden_dim=64)

        # 4. Classification Head
        self.classifier = nn.Sequential(
            nn.Dropout(p=dropout_rate),
            nn.Linear(embed_dim, 64),
            nn.ReLU(inplace=True),
            nn.Dropout(p=dropout_rate * 0.5),
            nn.Linear(64, num_classes),
        )

    def forward(self, x: torch.Tensor, return_attention: bool = False) -> torch.Tensor:
        """
        Forward pass.
        Args:
            x: Tensor of shape (Batch, 12, 1000)
            return_attention: If True, also return the temporal attention weights.
        Returns:
            logits: Tensor of shape (Batch, 5)
            [optional] attn_weights: Tensor of shape (Batch, 125, 1)
        """
        if x.dim() != 3 or x.shape[1] != self.in_channels:
            raise ValueError(
                f"Expected input shape (Batch, {self.in_channels}, Length), got {tuple(x.shape)}"
            )

        # Conv feature extraction: (B, C, L)
        feat = self.conv_stage1(x)
        feat = self.conv_stage2(feat)
        feat = self.conv_stage3(feat)  # (B, 128, 125)

        # Transpose to (B, Length=125, Dim=128) for attention
        seq = feat.transpose(1, 2)
        norm_seq = self.norm_before_attn(seq)

        # Self-Attention with residual connection
        attn_out, _ = self.self_attn(norm_seq, norm_seq, norm_seq)
        seq = self.norm_after_attn(seq + attn_out)

        # Temporal attention pooling
        context, attn_weights = self.temporal_pool(seq)  # context: (B, 128), weights: (B, 125, 1)

        # Classification logits
        logits = self.classifier(context)  # (B, 5)

        if return_attention:
            return logits, attn_weights
        return logits

    def count_parameters(self) -> Dict[str, int]:
        """Return total and trainable parameter counts."""
        total = sum(p.numel() for p in self.parameters())
        trainable = sum(p.numel() for p in self.parameters() if p.requires_grad)
        return {"total": total, "trainable": trainable}


if __name__ == "__main__":
    model = Attention1DCNN()
    params = model.count_parameters()
    print(f"Attention1DCNN initialized successfully.")
    print(f"Parameters: Total = {params['total']:,}, Trainable = {params['trainable']:,}")

    dummy_input = torch.randn(4, 12, 1000)
    logits, attn = model(dummy_input, return_attention=True)
    print(f"Input: {dummy_input.shape} -> Logits: {logits.shape}, Attention: {attn.shape}")
    assert logits.shape == (4, 5)
    assert attn.shape == (4, 125, 1)
    print("Sanity check passed!")
