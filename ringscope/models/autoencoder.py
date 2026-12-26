"""Small convolutional reconstruction model. Only conforming surfaces are used to fit it."""

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

from ringscope.geometry import annulus


class Reconstructor(nn.Module):
    def __init__(self):
        super().__init__()
        self.down = nn.Sequential(
            nn.Conv2d(1, 12, 5, 2, 2),
            nn.SiLU(),
            nn.Conv2d(12, 20, 3, 2, 1),
            nn.SiLU(),
            nn.Conv2d(20, 32, 3, 2, 1),
            nn.SiLU(),
            nn.Conv2d(32, 8, 3, 2, 1),
        )
        self.up = nn.Sequential(
            nn.ConvTranspose2d(8, 32, 4, 2, 1),
            nn.SiLU(),
            nn.ConvTranspose2d(32, 20, 4, 2, 1),
            nn.SiLU(),
            nn.ConvTranspose2d(20, 12, 4, 2, 1),
            nn.SiLU(),
            nn.ConvTranspose2d(12, 1, 4, 2, 1),
            nn.Sigmoid(),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.up(self.down(x))


def inputs(gray: np.ndarray) -> torch.Tensor:
    return torch.from_numpy(gray).float().unsqueeze(1) / 255.0


def fit(normal: np.ndarray, epochs: int = 26) -> tuple[Reconstructor, list[float]]:
    if len(normal) < 8 or epochs <= 0:
        raise ValueError("Training requires at least eight images and one epoch")
    torch.manual_seed(512)
    model = Reconstructor().train()
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.004)
    clean = inputs(normal)
    weights = 1 + 3 * torch.from_numpy(annulus()).float()
    curve = []
    for _ in range(epochs):
        total = 0.0
        for batch in torch.randperm(len(normal)).split(12):
            target = clean[batch]
            noisy = (target + torch.randn_like(target) * 0.017).clamp(0, 1)
            optimizer.zero_grad(set_to_none=True)
            loss = (weights * (model(noisy) - target).square()).mean()
            loss.backward()
            optimizer.step()
            total += float(loss.detach()) * len(target)
        curve.append(round(total / len(clean), 7))
    return model.eval(), curve


@torch.inference_mode()
def residual(model: Reconstructor, gray: np.ndarray) -> tuple[torch.Tensor, torch.Tensor]:
    x = inputs(gray)
    error = (model(x) - x).abs()
    response = F.avg_pool2d(error, 5, 1, 2)[:, 0] * torch.from_numpy(annulus())
    score = response.flatten(1).topk(20, dim=-1).values.mean(1)
    return score, response
