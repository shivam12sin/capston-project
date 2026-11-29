"""
Class-specific Temporal Grad-CAM for 1D Convolutional ECG Models.

Mathematical formulation:
    1. Feature maps from target layer: A in R^{C_feat x L_feat}
    2. Target class logit: y^c (scalar)
    3. Alpha weights: alpha_k^c = (1 / L_feat) * sum_{t=1}^{L_feat} (d y^c / d A_{k, t})
    4. Raw Localization map: L^c = ReLU(sum_k alpha_k^c A_k)
    5. Interpolation to original ECG signal length (1,000 samples)
    6. Min-max normalization to [0, 1]

DISCLAIMER: Research and educational prototype only. Grad-CAM saliency heatmaps indicate
network feature sensitivity and do NOT constitute clinical diagnostic proof or medical validation.
"""

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from typing import Dict, List, Optional, Tuple, Union

TARGET_CLASSES = ["NORM", "MI", "STTC", "CD", "HYP"]


class GradCAM1D:
    """
    1D Grad-CAM implementation supporting Baseline1DCNN and ResNet1D.
    """

    def __init__(self, model: nn.Module, target_layer: nn.Module):
        """
        Args:
            model: PyTorch model (in eval mode).
            target_layer: Specific Conv1d layer or Sequential stage from which activations are extracted.
        """
        self.model = model
        self.target_layer = target_layer
        self.gradients = None
        self.activations = None
        self.handles = []
        self._register_hooks()

    def _register_hooks(self):
        def forward_hook(module, input, output):
            self.activations = output

        def backward_hook(module, grad_in, grad_out):
            self.gradients = grad_out[0]

        self.handles.append(self.target_layer.register_forward_hook(forward_hook))
        self.handles.append(self.target_layer.register_full_backward_hook(backward_hook))

    def remove_hooks(self):
        """Clean up PyTorch hooks."""
        for handle in self.handles:
            handle.remove()
        self.handles = []

    def generate_cam(
        self,
        input_tensor: torch.Tensor,
        target_class_idx: int,
        target_length: int = 1000,
    ) -> np.ndarray:
        """
        Generate 1D Grad-CAM heatmap for a given input signal and target class.

        Args:
            input_tensor: Tensor of shape (1, 12, Length) or (12, Length).
            target_class_idx: Integer class index in [0, 4] for [NORM, MI, STTC, CD, HYP].
            target_length: Length of returned 1D heatmap (default 1,000).

        Returns:
            cam: 1D numpy array of shape (target_length,) with values in [0, 1].
        """
        self.model.eval()
        if input_tensor.dim() == 2:
            input_tensor = input_tensor.unsqueeze(0)  # (1, 12, L)

        input_tensor = input_tensor.clone().detach().requires_grad_(True)
        device = next(self.model.parameters()).device
        input_tensor = input_tensor.to(device)

        # Forward pass
        logits = self.model(input_tensor)
        if logits.dim() == 1:
            logits = logits.unsqueeze(0)

        # Zero existing gradients
        self.model.zero_grad()

        # Score for target class
        target_score = logits[0, target_class_idx]
        target_score.backward(retain_graph=True)

        if self.gradients is None or self.activations is None:
            raise RuntimeError("Failed to capture activations or gradients from target layer.")

        # Compute importance weights: Global average pooling over length dimension
        # gradients: (1, Channels, L_feat)
        weights = torch.mean(self.gradients, dim=2, keepdim=True)  # (1, Channels, 1)

        # Weighted combination of activation maps
        cam = torch.sum(weights * self.activations, dim=1, keepdim=True)  # (1, 1, L_feat)

        # Apply ReLU to retain features that positively correlate with the target class
        cam = F.relu(cam)

        # Interpolate to original signal length (1,000 samples)
        cam = F.interpolate(cam, size=target_length, mode="linear", align_corners=False)
        cam = cam.squeeze().cpu().detach().numpy()

        # Min-max normalization to [0, 1]
        cam_min, cam_max = np.min(cam), np.max(cam)
        if cam_max > cam_min:
            cam = (cam - cam_min) / (cam_max - cam_min)
        else:
            cam = np.zeros_like(cam)

        return cam

    def explain_record(
        self,
        input_tensor: torch.Tensor,
        predicted_probs: Optional[np.ndarray] = None,
        target_length: int = 1000,
    ) -> Dict[str, any]:
        """
        Generate explanations for all 5 superclasses for a single ECG record.

        Returns:
            Dict containing per-class heatmaps, raw probabilities, and clinical disclaimer.
        """
        explanations = {}
        for c_idx, c_name in enumerate(TARGET_CLASSES):
            cam = self.generate_cam(input_tensor, target_class_idx=c_idx, target_length=target_length)
            explanations[c_name] = cam.tolist()

        return {
            "heatmaps": explanations,
            "disclaimer": (
                "Research and education prototype only. Not for clinical diagnostic use. "
                "Grad-CAM heatmaps highlight model temporal activation regions and are not medical diagnoses."
            ),
        }
