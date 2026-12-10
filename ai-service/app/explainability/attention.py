"""Attention rollout for the ViT-B/16 (global) branch (Abnar & Zuidema, 2020).

Per layer: average attention over heads, add the identity (residual connection), re-normalise rows.
Rolling the layers together gives how much each input patch contributes to the CLS token. This is
an attention-based visualisation, NOT Grad-CAM, and must be labelled as such (PRD 7.1).

timm's fused attention (scaled_dot_product_attention) never materialises the attention matrix, so it is
switched off only while recording and always restored afterwards.
"""

from __future__ import annotations

import torch
import torch.nn.functional as F

from app.explainability.gradcam import normalise_maps
from app.models.hybrid import HybridDeepfakeNet


class _AttentionRecorder:
    def __init__(self, vit) -> None:
        self._vit = vit
        self._saved: list[tuple[object, bool]] = []
        self._hooks: list = []
        self.maps: list[torch.Tensor] = []

    def __enter__(self) -> "_AttentionRecorder":
        for block in self._vit.blocks:
            attn = block.attn
            self._saved.append((attn, attn.fused_attn))
            attn.fused_attn = False
            # attn_drop receives the softmaxed attention (B, heads, N, N); in eval mode it is the identity.
            self._hooks.append(attn.attn_drop.register_forward_hook(lambda _m, _i, out: self.maps.append(out.detach())))
        return self

    def __exit__(self, *exc) -> None:
        for h in self._hooks:
            h.remove()
        for attn, flag in self._saved:
            attn.fused_attn = flag


def rollout_from_maps(maps: list[torch.Tensor], num_prefix_tokens: int = 1) -> torch.Tensor:
    """Roll per-layer attention (each (B, heads, N, N), in layer order) into CLS -> patch contributions (B, P)."""
    eye = torch.eye(maps[0].shape[-1], device=maps[0].device)
    rollout = None
    for attn in maps:
        a = attn.mean(dim=1) + eye  # average heads, add the residual connection
        a = a / a.sum(dim=-1, keepdim=True)
        rollout = a if rollout is None else a @ rollout
    return rollout[:, 0, num_prefix_tokens:]


def attention_rollout(net: HybridDeepfakeNet, x: torch.Tensor, out_size: int = 224) -> torch.Tensor:
    """Return rollout maps of shape (B, out_size, out_size) in [0, 1] (CLS attention over input patches)."""
    was_training = net.training
    net.eval()
    try:
        with torch.no_grad(), _AttentionRecorder(net.vit) as rec:
            net.vit_features(x)
        if not rec.maps:
            raise RuntimeError("No attention maps were recorded")
        patches = rollout_from_maps(rec.maps, net.vit.num_prefix_tokens)  # (B, num_patches)
        side = int(round(patches.shape[-1] ** 0.5))
        grid = patches.reshape(-1, 1, side, side)
        grid = F.interpolate(grid, size=(out_size, out_size), mode="bilinear", align_corners=False)
        return normalise_maps(grid.squeeze(1))
    finally:
        net.train(was_training)
