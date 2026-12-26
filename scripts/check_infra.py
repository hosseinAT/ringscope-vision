"""Check the generated ARM resource graph without an Azure login."""

import json
import sys
from pathlib import Path


def check(file: Path) -> None:
    template = json.loads(file.read_bytes())
    resources = template["resources"]

    def only(kind: str) -> dict:
        (item,) = [obj for obj in resources if obj["type"] == kind]
        return item

    account = only("Microsoft.Storage/storageAccounts")["properties"]
    assert account["allowSharedKeyAccess"] is False
    assert account["allowBlobPublicAccess"] is False
    assert account["supportsHttpsTrafficOnly"] is True
    assert template["parameters"]["workerTag"]["defaultValue"] == ""
    job = only("Microsoft.App/jobs")
    assert job["identity"]["type"] == "UserAssigned"
    assert "condition" in job
    config = job["properties"]["configuration"]
    assert config["triggerType"] == "Event" and config["replicaTimeout"] < 600
    (rule,) = config["eventTriggerConfig"]["scale"]["rules"]
    assert rule["type"] == "azure-queue" and rule["identity"]
    assert "secrets" not in config
    assert sum(obj["type"] == "Microsoft.Authorization/roleAssignments" for obj in resources) == 5
    print("Storage, managed identity, scoped roles and event job contract verified")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
