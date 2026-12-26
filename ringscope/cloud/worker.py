"""Azure Storage batch contract. Queue records are content hashes, never URLs."""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from azure.core.exceptions import ResourceExistsError
from azure.identity import DefaultAzureCredential, ManagedIdentityCredential
from azure.storage.blob import BlobServiceClient, ContentSettings
from azure.storage.queue import QueueServiceClient

from ringscope.media import MAX_BYTES, validate
from ringscope.pipeline import inspect

if TYPE_CHECKING:
    from ringscope.models.detector import Inspector

QUEUE = "inspections"
DEAD = "inspection-errors"
INPUT = "frames"
OUTPUT = "reports"


@dataclass
class Store:
    blobs: BlobServiceClient
    queues: QueueServiceClient

    @classmethod
    def connect(cls) -> Store:
        account = os.environ["RS_ACCOUNT"]
        if not re.fullmatch(r"[a-z0-9]{3,24}", account):
            raise ValueError("Invalid storage account name")
        local = os.environ.get("RS_EMULATOR_KEY")
        if local:
            if account != "ringscopelab":
                raise ValueError("Emulator credentials are restricted to the local test account")
            # Deliberately use fixed loopback endpoints for local account keys.
            return cls(
                BlobServiceClient(
                    f"http://127.0.0.1:10000/{account}", credential=local, api_version="2023-11-03"
                ),
                QueueServiceClient(
                    f"http://127.0.0.1:10001/{account}", credential=local, api_version="2023-11-03"
                ),
            )
        principal = os.environ.get("RS_IDENTITY")
        credential = (
            ManagedIdentityCredential(client_id=principal)
            if principal
            else DefaultAzureCredential(exclude_interactive_browser_credential=True)
        )
        return cls(
            BlobServiceClient(f"https://{account}.blob.core.windows.net", credential=credential),
            QueueServiceClient(f"https://{account}.queue.core.windows.net", credential=credential),
        )

    def bootstrap_emulator(self) -> None:
        if not os.environ.get("RS_EMULATOR_KEY") or self.blobs.account_name != "ringscopelab":
            raise ValueError("Provision Azure resources with Bicep")
        for bucket in [INPUT, OUTPUT]:
            try:
                self.blobs.create_container(bucket)
            except ResourceExistsError:
                pass
        for channel in [QUEUE, DEAD]:
            try:
                self.queues.create_queue(channel)
            except ResourceExistsError:
                pass

    def submit(self, data: bytes) -> str:
        validate(data)
        key = hashlib.sha256(data).hexdigest()
        try:
            self.blobs.get_blob_client(INPUT, key).upload_blob(data, overwrite=False)
        except ResourceExistsError:
            pass
        self.queues.get_queue_client(QUEUE).send_message(key)
        return key

    def process(self, key: str, model: Inspector) -> str:
        if re.fullmatch("[a-f0-9]{64}", key) is None:
            raise ValueError("Invalid content key")
        output = self.blobs.get_blob_client(OUTPUT, f"{model.version}/{key}.json")
        if output.exists():
            return "duplicate"
        source = self.blobs.get_blob_client(INPUT, key)
        if source.get_blob_properties().size > MAX_BYTES:
            raise ValueError("Input exceeds the upload limit")
        data = source.download_blob(offset=0, length=MAX_BYTES + 1).readall()
        if hashlib.sha256(data).hexdigest() != key:
            raise ValueError("Input digest mismatch")
        report = inspect(data, model, previews=False)
        try:
            output.upload_blob(
                json.dumps(report, allow_nan=False).encode(),
                overwrite=False,
                content_settings=ContentSettings(content_type="application/json"),
            )
        except ResourceExistsError:
            return "duplicate"
        return "stored"

    def run_one(self, model: Inspector) -> str:
        queue = self.queues.get_queue_client(QUEUE)
        message = queue.receive_message(visibility_timeout=600)
        if message is None:
            return "empty"
        try:
            outcome = self.process(message.content, model)
        except ValueError:
            outcome = "invalid"
        except Exception:
            # Leave transient failures invisible until the lease expires.
            if message.dequeue_count < 3:
                raise
            outcome = "exhausted"
        if outcome in {"invalid", "exhausted"}:
            marker = {
                "job": hashlib.sha256(message.content.encode()).hexdigest(),
                "reason": outcome,
                "attempts": message.dequeue_count,
            }
            self.queues.get_queue_client(DEAD).send_message(json.dumps(marker))
        # Never acknowledge a job until either a result or an error record is durable.
        queue.delete_message(message)
        return outcome
