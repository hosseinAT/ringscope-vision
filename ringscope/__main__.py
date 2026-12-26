"""Command-line entry point for development, inspection and batch jobs."""

import argparse
import json
from pathlib import Path

from .media import read_media
from .models.detector import Inspector, prepare
from .pipeline import export_csv, inspect
from .settings import ARTIFACT, HOME
from .synthetic import fixtures, sequence


def media_samples() -> None:
    from .robustness import SCENARIOS, simulate

    fixtures(HOME / "media")
    simulate(SCENARIOS[-1], HOME / "media" / "glare.mp4")
    sequence(HOME / "media" / "stress.mp4", seed=91000, glare=True)


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m ringscope")
    actions = p.add_subparsers(dest="action", required=True)
    for mode in ("prepare", "evaluate"):
        cmd = actions.add_parser(mode)
        cmd.add_argument(
            "--base", action="store_true", help="Reference model without imaging augmentation"
        )
    for mode in ("inspect", "submit"):
        cmd = actions.add_parser(mode)
        cmd.add_argument("input", type=Path)
    actions.add_parser("worker")
    actions.add_parser("openapi")
    desk = actions.add_parser("serve")
    desk.add_argument("--host", default="127.0.0.1")
    desk.add_argument("--port", default=8040, type=int)
    page = actions.add_parser("offline")
    page.add_argument("file", type=Path)
    args = p.parse_args()
    base = getattr(args, "base", False)
    target = HOME / "base.safetensors" if base else ARTIFACT
    if args.action == "prepare":
        print(prepare(target, augmented=not base))
        if not base:
            media_samples()
    elif args.action == "evaluate":
        from .evaluation import evaluate

        evaluate(Inspector(target), HOME / ("reference" if base else "reports"))
    elif args.action == "inspect":
        report = inspect(read_media(args.input), Inspector(), previews=False)
        dest = HOME / "results" / report["model"]
        dest.mkdir(exist_ok=True, parents=True)
        path = dest / report["source"]
        path.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n")
        path.with_suffix(".csv").write_text(export_csv(report))
        print(path, report["counts"])
    elif args.action == "serve":
        import uvicorn

        uvicorn.run("ringscope.service:app", host=args.host, port=args.port, access_log=False)
    elif args.action == "openapi":
        from .service import app

        print(json.dumps(app.openapi(), indent=2, sort_keys=True, ensure_ascii=False))
    elif args.action == "offline":
        from .service import save_offline

        save_offline(args.file)
    else:
        from .cloud.worker import Store

        storage = Store.connect()
        if args.action == "worker":
            print(storage.run_one(Inspector()))
        else:
            print(storage.submit(read_media(args.input)))


if __name__ == "__main__":
    main()
