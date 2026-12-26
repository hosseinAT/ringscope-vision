"""A PatchCore variant with a projected greedy coreset and ViT patch descriptors."""

import torch
import torch.nn.functional as F

from ringscope.geometry import annulus
from ringscope.settings import SIZE

MASK = torch.from_numpy(annulus(14).reshape(-1))
ROI = torch.from_numpy(annulus())


def coreset(samples: torch.Tensor, budget: int, seed: int = 814) -> torch.Tensor:
    """Farthest-first traversal in a seeded 64-D random projection. Keep full descriptors."""
    if samples.ndim != 2 or len(samples) < 2 or budget < 2:
        raise ValueError("Cannot build a patch memory with less than two descriptors")
    generator = torch.Generator().manual_seed(seed)
    projection = torch.randn((samples.shape[1], 64), generator=generator) / 8
    sketch = samples @ projection
    nearest = torch.full((len(samples),), float("inf"))
    ids = []
    index = int(torch.argmax((sketch - sketch.mean(0)).square().sum(1)))
    for _ in range(min(budget, len(samples))):
        ids.append(index)
        gap = (sketch - sketch[index]).square().sum(1)
        nearest = torch.minimum(nearest, gap)
        nearest[index] = -1
        index = int(nearest.argmax())
    return samples[ids].contiguous()


def build(descriptors: torch.Tensor, budget: int = 384) -> torch.Tensor:
    samples = descriptors[:, MASK].flatten(0, 1)
    return coreset(samples, budget)


def distance_map(query: torch.Tensor, memory: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    """Assign the hottest patch a neighborhood-dependent image score."""
    n = len(query)
    active = query[:, MASK]
    flat = active.flatten(0, 1)
    dist = torch.cdist(flat, memory).reshape(n, -1, len(memory))
    nearest, indices = dist.min(-1)
    score, hot = nearest.max(-1)
    rows = torch.arange(n)
    selected = memory[indices[rows, hot]]
    neighbors = torch.cdist(selected, memory).topk(min(9, len(memory)), largest=False).indices
    neighborhood = torch.gather(dist[rows, hot], 1, neighbors)
    weight = 1 - (score - torch.logsumexp(neighborhood, dim=1)).exp()
    grid = torch.zeros(n, 196)
    grid[:, MASK] = nearest
    dense = F.interpolate(
        grid.reshape(n, 1, 14, 14), size=(SIZE, SIZE), mode="bilinear", align_corners=False
    )
    return score * weight, dense[:, 0] * ROI
