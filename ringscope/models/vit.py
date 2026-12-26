"""Frozen ViT-Tiny patch extraction using a pinned public checkpoint."""

import hashlib
import tempfile
import urllib.request
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from safetensors.torch import load_file

from ringscope.settings import WEIGHTS

REVISION = "7d3afdd0cf93ad84d986eb2d6bcc5812ebd0b106"
URL = f"https://huggingface.co/timm/vit_tiny_patch16_224.augreg_in21k_ft_in1k/resolve/{REVISION}/model.safetensors"
SHA256 = "fecf81b492bd13ee7a5297cb74d1d417aac8bf7e1b7d96aed89c4691984587ed"


def digest(path: Path) -> str:
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def acquire(path: Path = WEIGHTS) -> None:
    if path.exists() and digest(path) == SHA256:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        stage = Path(tmp) / "checkpoint"
        with urllib.request.urlopen(URL, timeout=150) as response:
            stage.write_bytes(response.read(24500000))
        if digest(stage) != SHA256:
            raise ValueError("ViT weight checksum failed")
        stage.replace(path)


class Extractor:
    """Use blocks 3 and 7, skipping the classifier and the final five blocks."""

    def __init__(self, path: Path = WEIGHTS):
        if not path.is_file() or digest(path) != SHA256:
            raise ValueError("Missing or damaged weights. Run python -m ringscope prepare")
        self.params = load_file(str(path), device="cpu")

    def layer(self, x: torch.Tensor, name: str) -> torch.Tensor:
        return F.linear(x, self.params[name + ".weight"], self.params[name + ".bias"])

    def norm(self, x: torch.Tensor, name: str) -> torch.Tensor:
        return F.layer_norm(x, (192,), self.params[name + ".weight"], self.params[name + ".bias"], 1e-6)

    @torch.inference_mode()
    def __call__(self, gray: np.ndarray) -> torch.Tensor:
        p = self.params
        n = len(gray)
        imgs = torch.from_numpy(gray).float().unsqueeze(1) / 127.5 - 1
        rgb = F.interpolate(imgs, size=(224, 224), mode="bicubic", align_corners=False).expand(
            -1, 3, -1, -1
        )
        embedded = F.conv2d(rgb, p["patch_embed.proj.weight"], p["patch_embed.proj.bias"], stride=16)
        tokens = torch.cat([p["cls_token"].expand(n, -1, -1), embedded.flatten(2).transpose(1, 2)], 1)
        tokens = tokens + p["pos_embed"]
        features = []
        for i in range(7):
            prefix = f"blocks.{i}."
            qkv = self.layer(self.norm(tokens, prefix + "norm1"), prefix + "attn.qkv")
            q, k, v = qkv.reshape(n, 197, 3, 3, 64).permute(2, 0, 3, 1, 4).unbind()
            context = F.scaled_dot_product_attention(q, k, v).transpose(1, 2).reshape(n, 197, 192)
            tokens = tokens + self.layer(context, prefix + "attn.proj")
            hidden = F.gelu(self.layer(self.norm(tokens, prefix + "norm2"), prefix + "mlp.fc1"))
            tokens = tokens + self.layer(hidden, prefix + "mlp.fc2")
            if i in (2, 6):
                patches = F.layer_norm(tokens[:, 1:], (192,))
                grid = patches.transpose(1, 2).reshape(n, 192, 14, 14)
                pooled = F.avg_pool2d(grid, 3, 1, 1, count_include_pad=False).flatten(2).transpose(1, 2)
                features.extend([F.normalize(patches, dim=-1), 0.5 * F.normalize(pooled, dim=-1)])
        return F.normalize(torch.cat(features, -1), dim=-1).contiguous()
