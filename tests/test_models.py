import numpy as np
import pytest
import torch

from ringscope.geometry import annulus, locate, region
from ringscope.models.autoencoder import fit, residual
from ringscope.models.detector import grade, normal_data
from ringscope.models.patchcore import MASK, coreset, distance_map
from ringscope.models.vit import SHA256, Extractor, digest
from ringscope.settings import WEIGHTS
from ringscope.synthetic import still


def test_hash_and_frozen_transformer(model):
    assert digest(WEIGHTS) == SHA256
    result = model.encoder(normal_data(4100, 2))
    assert result.shape == (2, 196, 768)
    assert not result.requires_grad
    assert torch.allclose(result.norm(dim=-1), torch.ones(2, 196), atol=0.00001)


def test_reject_unverified_model(tmp_path):
    p = tmp_path / "file"
    p.write_bytes(b"damaged")
    with pytest.raises(ValueError):
        Extractor(p)


def test_coreset_is_repeatable_and_keeps_real_examples():
    bank = torch.randn((120, 16), generator=torch.Generator().manual_seed(25))
    sample = coreset(bank, 16)
    assert torch.equal(sample, coreset(bank, 16))
    assert torch.unique(sample, dim=0).shape == (16, 16)
    assert all(any(torch.equal(x, row) for x in bank) for row in sample)
    with pytest.raises(ValueError):
        coreset(bank, 1)


def test_nearest_patch_has_bounded_response(model):
    desc = model.encoder(normal_data(4010, 2))
    scores, grid = distance_map(desc, desc[:, MASK].flatten(0, 1))
    assert torch.all(scores < 0.003)
    assert grid.shape == (2, 128, 128)
    assert not grid[:, ~annulus()].any()


def test_autoencoder_training_and_noise(model):
    raw = normal_data(4050, 8)
    ae, curve = fit(raw, epochs=2)
    assert len(curve) == 2 and np.isfinite(curve).all()
    scores, err = residual(ae, raw)
    assert err.shape == (8, 128, 128) and torch.all(scores >= 0)
    with pytest.raises(ValueError):
        fit(raw[:3])


@pytest.mark.parametrize(
    "value,status",
    [(0.1, "pass"), (0.949, "pass"), (0.95, "review"), (1.09, "review"), (1.1, "reject")],
)
def test_bands(value, status):
    assert grade(value) == status


@pytest.mark.parametrize("x", [float("inf"), float("nan"), -1.0])
def test_bad_value(x):
    with pytest.raises(ValueError):
        grade(x)


def test_scratch_is_detectable_on_unseen_sample(model):
    batch = []
    for name in ("normal", "scratch"):
        photo, _ = still(20251, name)
        (ring,) = locate(photo)
        batch.append(region(photo, ring))
    good, bad = model.inspect(np.stack(batch))
    assert bad.score > 1.1 and good.score < 1.1
    assert bad.heatmap.max() > good.heatmap.max()


@pytest.mark.parametrize("shape", [(33, 128, 128), (0, 128, 128), (3, 96, 96), (128, 128)])
def test_bad_input_shape(model, shape):
    with pytest.raises(ValueError):
        model.inspect(np.zeros(shape, dtype=np.uint8))


def test_shifted_image_batch_ablation(model):
    from ringscope.evaluation import images

    stats = images(model, stress=True)
    assert stats["count"] == 96 and not stats["unlocated"]
    assert stats["decisions"]["fusion"]["fp"] <= 4
    assert stats["decisions"]["fusion"]["recall"] >= 0.85
    assert stats["pointing"]["hits"] >= 37
