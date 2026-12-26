"""Fit and reload an immutable detector. Calibration uses a second clean batch."""

import json
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import torch
from safetensors.torch import load_file, save_file

from ringscope.geometry import annulus, locate, region
from ringscope.models import autoencoder, patchcore
from ringscope.models.vit import Extractor, acquire, digest
from ringscope.settings import ARTIFACT
from ringscope.synthetic import still


@dataclass(frozen=True)
class Evidence:
    patchcore: float
    autoencoder: float
    score: float
    heatmap: np.ndarray


def grade(score: float) -> str:
    if not np.isfinite(score) or score < 0:
        raise ValueError("Invalid anomaly score")
    if score >= 1.10:
        return "reject"
    return "review" if score >= 0.95 else "pass"


def normal_data(start: int, count: int, vary: bool = False) -> np.ndarray:
    examples = []
    for n in range(start, start + count):
        rgb, _ = still(n)
        if vary:
            rand = np.random.default_rng(n + 47100)
            rgb = cv2.GaussianBlur(
                np.clip(rgb * rand.uniform(0.80, 1.22), 0, 255).astype(np.uint8),
                (9, 9),
                rand.uniform(0.6, 1.95),
            )
            quality = int(rand.integers(50, 90))
            decoded = cv2.imdecode(cv2.imencode(".jpg", rgb, [cv2.IMWRITE_JPEG_QUALITY, quality])[1], 1)
            if decoded is None:
                raise RuntimeError("Acquisition simulation failed")
            rgb = decoded
        (ring,) = locate(rgb)
        examples.append(region(rgb, ring))
    return np.stack(examples)


def prepare(target: Path = ARTIFACT, *, augmented: bool = False) -> dict:
    acquire()
    target.parent.mkdir(exist_ok=True, parents=True)
    normal = normal_data(1000, 60)
    validation = normal_data(3000, 48)
    if augmented:
        normal = np.concatenate([normal, normal_data(5000, 60, True)])
        validation = np.concatenate([validation, normal_data(7000, 48, True)])
    encoder = Extractor()
    descriptors = torch.cat([encoder(x) for x in np.array_split(normal, len(normal) // 12)])
    memory = patchcore.build(descriptors, 768 if augmented else 384)
    ae, curve = autoencoder.fit(normal)
    pc, hm = patchcore.distance_map(
        torch.cat([encoder(x) for x in np.array_split(validation, len(validation) // 12)]), memory
    )
    ac, err = autoencoder.residual(ae, validation)
    reference = torch.stack((pc, ac), 1).quantile(0.975, dim=0)
    # Position-specific background reduces responses to the machined inner shoulders.
    payload = {
        "memory": memory,
        "reference": reference,
        "patch_bg": hm.mean(0),
        "ae_bg": err.mean(0),
        **{"ae." + key: v.contiguous() for key, v in ae.state_dict().items()},
    }
    temp = target.with_suffix(".tmp")
    save_file(payload, str(temp))
    temp.replace(target)
    report = dict(
        training=len(normal),
        calibration=len(validation),
        patches=len(normal) * int(patchcore.MASK.sum()),
        coreset=len(memory),
        thresholds=[float(n) for n in reference],
        loss=curve,
    )
    target.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n")
    return report


class Inspector:
    def __init__(self, source: Path = ARTIFACT):
        self.encoder = Extractor()
        data = load_file(str(source))
        self.memory = data["memory"]
        self.reference = data["reference"]
        if (
            self.reference.shape != (2,)
            or not torch.isfinite(self.reference).all()
            or bool((self.reference <= 0).any())
        ):
            raise ValueError("Invalid model calibration")
        self.ae = autoencoder.Reconstructor()
        self.ae.load_state_dict({k[3:]: v for k, v in data.items() if k.startswith("ae.")})
        self.ae.eval()
        self.background = (data["patch_bg"], data["ae_bg"])
        self.version = digest(source)[:12]

    @torch.inference_mode()
    def inspect(self, gray: np.ndarray) -> list[Evidence]:
        if (
            gray.ndim != 3
            or gray.shape[1:] != (128, 128)
            or gray.dtype != np.uint8
            or not 1 <= len(gray) <= 32
        ):
            raise ValueError("Expected 1 to 32 grayscale crops of 128 by 128 pixels")
        patch, h1 = patchcore.distance_map(self.encoder(gray), self.memory)
        ae, h2 = autoencoder.residual(self.ae, gray)
        scaled = torch.stack((patch, ae), 1) / self.reference
        fusion = scaled[:, 0] * 0.55 + scaled[:, 1] * 0.45
        maps = (
            0.55 * (h1 - self.background[0]).relu() / self.reference[0]
            + 0.45 * (h2 - self.background[1]).relu() / self.reference[1]
        )
        maps *= torch.from_numpy(annulus())
        return [
            Evidence(float(p), float(a), float(s), m.numpy())
            for (p, a), s, m in zip(scaled, fusion, maps, strict=True)
        ]
