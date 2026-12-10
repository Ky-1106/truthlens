"""Grad-CAM for the EfficientNet-B0 (local / CNN) branch.

Target: the fused "Manipulated-like" logit. The map shows which spatial regions of the final EfficientNet
feature map (7x7, before pooling) INCREASED the manipulated-like score. The ViT branch is held constant,
so this explains the CNN branch only and must be labelled as such (PRD 7.1).

Implemented directly (no pytorch-grad-cam dependency: its opencv-python requirement would clash with
opencv-python-headless). Standard Grad-CAM: weights = spatial mean of the gradients, map = ReLU(sum_k w_k A_k).
"""

from __future__ import annotations

import torch
import torch.nn.functional as F

from app.models.hybrid import HybridDeepfakeNet


def normalise_maps(maps: torch.Tensor) -> torch.Tensor:
    """Per-image min-max scaling to [0, 1]; a flat map becomes all zeros (no false structure)."""
    flat = maps.flatten(1)
    lo, hi = flat.min(1).values, flat.max(1).values
    span = (hi - lo).clamp_min(1e-12)
    out = (flat - lo[:, None]) / span[:, None]
    out[(hi - lo) < 1e-12] = 0.0
    return out.view_as(maps)


def gradcam(net: HybridDeepfakeNet, x: torch.Tensor, out_size: int = 224) -> torch.Tensor:
    """Return Grad-CAM maps of shape (B, out_size, out_size) in [0, 1] for inputs x (B,3,224,224)."""
    was_training = net.training
    net.eval()
    try:
        with torch.enable_grad():
            x = x.detach()
            feat = net.cnn(x)  # (B, 1280, 7, 7): last conv features, before pooling
            with torch.no_grad():
                global_feat = net.vit_features(x)  # constant w.r.t. the CNN branch
            logit = net.head(net.fuse(net.cnn_pool(feat).flatten(1), global_feat)).squeeze(1)
            # autograd.grad: no gradients are accumulated into model parameters.
            (grads,) = torch.autograd.grad(logit.sum(), feat)
        weights = grads.mean(dim=(2, 3), keepdim=True)
        cam = F.relu((weights * feat).sum(dim=1, keepdim=True)).detach()  # (B,1,7,7)
        cam = F.interpolate(cam, size=(out_size, out_size), mode="bilinear", align_corners=False)
        return normalise_maps(cam.squeeze(1))
    finally:
        net.train(was_training)
