"""Hybrid EfficientNet-B0 + ViT-B/16 deepfake classifier (PRD section 7.1).

    face crop (3x224x224)
        |-- EfficientNet-B0 ---> pooled local features (1280) --> projection --> 512
        |-- ViT-B/16        ---> CLS global features   (768)  --> projection --> 512
                                          concat (1024) --> MLP head --> 1 logit

The single logit is the log-odds of the "Manipulated-like" class, trained with binary
cross-entropy with logits. Calibration (temperature scaling) is fitted separately on validation
data and applied at inference; see app/models/calibration.py.
"""

from __future__ import annotations

import timm
import torch
from torch import nn

CNN_NAME = "efficientnet_b0"
VIT_NAME = "vit_base_patch16_224"
CNN_DIM = 1280
VIT_DIM = 768
PROJ_DIM = 512


class HybridDeepfakeNet(nn.Module):
    def __init__(self, pretrained: bool = True, dropout: float = 0.3) -> None:
        super().__init__()
        # num_classes=0 / global_pool="" strips the ImageNet classifier heads.
        self.cnn = timm.create_model(CNN_NAME, pretrained=pretrained, num_classes=0, global_pool="")
        self.vit = timm.create_model(VIT_NAME, pretrained=pretrained, num_classes=0)
        self.cnn_pool = nn.AdaptiveAvgPool2d(1)

        self.cnn_proj = nn.Sequential(nn.Linear(CNN_DIM, PROJ_DIM), nn.LayerNorm(PROJ_DIM), nn.GELU())
        self.vit_proj = nn.Sequential(nn.Linear(VIT_DIM, PROJ_DIM), nn.LayerNorm(PROJ_DIM), nn.GELU())
        self.head = nn.Sequential(
            nn.Dropout(dropout),
            nn.Linear(2 * PROJ_DIM, 256),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(256, 1),
        )

    # -- feature extraction (also used by the explainability code in Phase 4) ----------------
    def cnn_features(self, x: torch.Tensor) -> torch.Tensor:
        """Local texture features: (B,1280) after global average pooling."""
        return self.cnn_pool(self.cnn(x)).flatten(1)

    def vit_features(self, x: torch.Tensor) -> torch.Tensor:
        """Global contextual features: (B,768) CLS token after the final norm."""
        return self.vit(x)

    def fuse(self, local_feat: torch.Tensor, global_feat: torch.Tensor) -> torch.Tensor:
        return torch.cat([self.cnn_proj(local_feat), self.vit_proj(global_feat)], dim=1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """Return logits of shape (B,): log-odds that the input is manipulated."""
        fused = self.fuse(self.cnn_features(x), self.vit_features(x))
        return self.head(fused).squeeze(1)

    # -- transfer-learning schedule ------------------------------------------------------------
    def set_stage(self, stage: str) -> None:
        """Freeze / unfreeze layers.

        ``head``    : backbones frozen, only projections + MLP head train (fast, low memory).
        ``partial`` : additionally unfreeze the last EfficientNet blocks and the last 2 ViT blocks.
        ``full``    : everything trains (needs a large GPU).
        """
        if stage not in ("head", "partial", "full"):
            raise ValueError(f"unknown stage {stage!r}")
        for p in self.parameters():
            p.requires_grad = True
        if stage == "full":
            return
        for p in list(self.cnn.parameters()) + list(self.vit.parameters()):
            p.requires_grad = False
        if stage == "partial":
            for module in (self.cnn.blocks[-2:], self.cnn.conv_head, self.cnn.bn2,
                           self.vit.blocks[-2:], self.vit.norm):
                for p in module.parameters():
                    p.requires_grad = True

    def backbone_parameters(self) -> list[nn.Parameter]:
        return [p for p in list(self.cnn.parameters()) + list(self.vit.parameters()) if p.requires_grad]

    def head_parameters(self) -> list[nn.Parameter]:
        mods = (self.cnn_proj, self.vit_proj, self.head)
        return [p for m in mods for p in m.parameters()]

    def train(self, mode: bool = True) -> "HybridDeepfakeNet":
        """Keep EfficientNet BatchNorm running statistics fixed in every stage.

        With the small batches that fit a 4 GB GPU, updating BatchNorm statistics is noisy and can
        degrade the pretrained features. The BN affine parameters can still be fine-tuned.
        """
        super().train(mode)
        if mode:
            for m in self.cnn.modules():
                if isinstance(m, nn.modules.batchnorm._BatchNorm):
                    m.eval()
        return self
