import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from ringscope.cloud.worker import Store
from ringscope.evaluation import metrics
from ringscope.service import app
from ringscope.settings import HOME


@pytest.fixture(scope="module")
def web():
    with TestClient(app) as c:
        yield c


def test_service_contract(web):
    assert "RingScope Vision" in web.get("/").text
    assert web.get("/healthz").json()["ok"]
    assert web.get("/openapi.json").json() == json.loads(Path("docs/openapi.json").read_bytes())
    assert web.get("/api/comparison").json()["augmented"]["images"]["count"] == 96
    assert web.get("/api/demo/unknown").status_code == 404
    response = web.get("/api/demo/image")
    assert response.headers["cache-control"] == "no-store" and response.json()["counts"]["reject"] == 1


def test_upload(web):
    headers = {"content-type": "application/octet-stream"}
    response = web.post(
        "/api/inspect", content=(HOME / "media" / "stain.png").read_bytes(), headers=headers
    )
    assert response.status_code == 200 and response.json()["events"][0]["state"] == "reject"
    assert web.post("/api/inspect", content=b"x", headers=headers).status_code == 422
    assert web.post("/api/inspect", content=b"x").status_code == 415
    assert (
        web.post(
            "/api/inspect", content=b"x", headers={**headers, "sec-fetch-site": "cross-site"}
        ).status_code
        == 403
    )
    assert web.get("/healthz", headers={"host": "remote.invalid"}).status_code == 400


def test_auc_handles_ties_and_reversed_labels():
    assert metrics([1, 1], [False, True])["auc"] == 0.5
    assert metrics([0.5, 1.4], [False, True])["f1"] == 1
    assert metrics([1.5, 0.9], [False, True])["auc"] == 0
    with pytest.raises(ValueError):
        metrics([1], [True])


@pytest.mark.parametrize("account", ["x", "/path", "ringscope.example", "realaccount"])
def test_emulator_credentials_cannot_target_remote(monkeypatch, account):
    monkeypatch.setenv("RS_EMULATOR_KEY", "local-test")
    monkeypatch.setenv("RS_ACCOUNT", account)
    with pytest.raises(ValueError):
        Store.connect()


@pytest.mark.parametrize("key", ["bad", "abc/def", "a" * 65, "z" * 64, "https://invalid.test"])
def test_jobs_cannot_specify_urls_or_paths(key, model):
    with pytest.raises(ValueError):
        Store(None, None).process(key, model)


def test_failed_message_retains_lease_and_eventually_goes_to_error_queue(monkeypatch, model):
    marker = SimpleNamespace(content="4" * 64, dequeue_count=1)
    records = []
    removed = []
    fake = SimpleNamespace(
        receive_message=lambda **kw: marker, send_message=records.append, delete_message=removed.append
    )
    store = Store(None, SimpleNamespace(get_queue_client=lambda name: fake))

    def error(*args):
        raise ConnectionError

    monkeypatch.setattr(store, "process", error)
    with pytest.raises(ConnectionError):
        store.run_one(model)
    assert not removed
    marker.dequeue_count = 3
    assert store.run_one(model) == "exhausted"
    assert len(removed) == len(records) == 1 and marker.content not in records[0]


def test_benchmark_accounting():
    for edition in ["augmented", "base"]:
        for name in ["images", "images_shift"]:
            record = json.loads(Path("benchmarks", edition, name + ".json").read_bytes())
            assert len(record["cases"]) + len(record["unlocated"]) == record["count"] == 96
            for key, summary in record["decisions"].items():
                assert (
                    metrics(
                        [e[key] for e in record["cases"]],
                        [e["fault"] != "normal" for e in record["cases"]],
                    )
                    == summary
                )
