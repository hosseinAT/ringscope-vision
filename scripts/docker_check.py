"""Check the real container via its loopback endpoint, without local ML dependencies."""

import json
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener


def check():
    client = build_opener(ProxyHandler({}))
    root = "http://127.0.0.1:8051"
    with client.open(root + "/healthz", timeout=10) as answer:
        assert json.load(answer)["ok"]
    upload = Request(
        root + "/api/inspect",
        data=Path("data/scratch.png").read_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    with client.open(upload, timeout=60) as answer:
        assert json.load(answer)["counts"]["reject"] == 1
    with client.open(root + "/api/demo/line", timeout=120) as answer:
        result = json.load(answer)
        assert result["counts"]["reject"] == 5 and len(result["events"]) == 12
        print("Docker image and video passed", result["counts"])


if __name__ == "__main__":
    check()
