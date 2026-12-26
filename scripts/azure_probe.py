"""Exercise SDK I/O through Azurite, including retries, duplicate uploads and invalid work."""

import json
import os

from ringscope.cloud.worker import DEAD, INPUT, OUTPUT, QUEUE, Store
from ringscope.models.detector import Inspector
from ringscope.settings import HOME


def main():
    if os.environ.get("RS_ACCOUNT") != "ringscopelab" or not os.environ.get("RS_EMULATOR_KEY"):
        raise RuntimeError("Run using scripts/azure_local.sh")
    model = Inspector()
    store = Store.connect()
    store.bootstrap_emulator()
    assert store.run_one(model) == "empty"
    for filename, count in [("scratch.png", 1), ("line.mp4", 12)]:
        data = (HOME / "media" / filename).read_bytes()
        key = store.submit(data)
        assert store.submit(data) == key
        assert store.run_one(model) == "stored"
        assert store.run_one(model) == "duplicate"
        obj = store.blobs.get_blob_client(OUTPUT, f"{model.version}/{key}.json")
        report = json.loads(obj.download_blob().readall())
        assert len(report["events"]) == count and report["source"] == key
        assert not report["timeline"] and "crop" not in report["events"][0]
        print(filename, "stored exactly once", report["counts"])
    jobs = store.queues.get_queue_client(QUEUE)
    errors = store.queues.get_queue_client(DEAD)
    bad = "b" * 64
    store.blobs.get_blob_client(INPUT, bad).upload_blob(b"wrong payload")
    for invalid in ("unexpected/key", bad):
        jobs.send_message(invalid)
        assert store.run_one(model) == "invalid"
        message = errors.receive_message()
        assert message and json.loads(message.content)["reason"] == "invalid"
        errors.delete_message(message)
    assert store.run_one(model) == "empty"
    assert len(list(store.blobs.get_container_client(OUTPUT).list_blobs())) == 2
    print("Azurite passed: image, video, duplicate delivery, malformed job and mismatched digest")


if __name__ == "__main__":
    main()
