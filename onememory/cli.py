"""Command line interface for OneMemory.

Usage:
    python -m onememory.cli run --task TEXT | --task-file FILE \
        --project DIR --mode learn|recall --datapack ID \
        --workdir DIR --report FILE

``--workdir`` is a fresh copy the agent works in: ``--project`` is copied
into it first, so the checked-in project stays pristine. The JSON report
is printed to stdout and, when ``--report`` is given, written to that file.

Meko and LLM credentials come from the environment (see onememory.meko
and onememory.llm): MEKO_API_KEY or MEKO_HELPER, LLM_API_KEY or
LLM_COMMAND. No secret is ever accepted as a command-line argument.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from .agent import PROJECT_STANDARD, run_session
from .llm import ChatClient
from .meko import DEFAULT_DATAPACK_ID, MekoClient


def _fresh_workdir(project_dir, workdir):
    project = Path(project_dir).resolve()
    if not project.is_dir():
        raise SystemExit(f"project directory does not exist: {project_dir}")
    target = Path(workdir).resolve()
    if target.exists():
        shutil.rmtree(target)
    # standards.md is deliberately NOT copied: it is the project standard
    # the agent must learn (learn mode, via --standards-file) or recall
    # from Meko (recall mode). Copying it would hand session 2 the rules
    # in its project snapshot and the recall would prove nothing.
    shutil.copytree(project, target, ignore=shutil.ignore_patterns("standards.md"))
    return target


def cmd_run(args):
    if args.task and args.task_file:
        raise SystemExit("give exactly one of --task and --task-file")
    if args.task_file:
        task = Path(args.task_file).read_text(encoding="utf-8").strip()
    elif args.task:
        task = args.task
    else:
        raise SystemExit("give --task TEXT or --task-file FILE")

    workdir = _fresh_workdir(args.project, args.workdir)
    standards_path = None
    if args.standards_file:
        standards_path = args.standards_file
    elif (Path(args.project) / "standards.md").is_file():
        # Read from the pristine project dir: standards.md is excluded
        # from the workdir copy (see _fresh_workdir).
        standards_path = str(Path(args.project) / "standards.md")
    standards_text = PROJECT_STANDARD
    if standards_path:
        standards_text = Path(standards_path).read_text(encoding="utf-8").strip()

    meko = MekoClient(datapack_id=args.datapack)
    llm = ChatClient()
    report = run_session(
        task, str(workdir), args.mode, meko, llm,
        standards_text=standards_text,
        standards_path=standards_path,
        learn_artifact_hash=args.learn_artifact_hash,
        title_prefix=args.title_prefix,
    )
    report["project"] = str(Path(args.project).resolve())
    report["workdir"] = str(workdir)
    text = json.dumps(report, indent=2, ensure_ascii=False)
    if args.report:
        Path(args.report).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if not report["errors"] else 1


def cmd_offline_demo(args):
    from .offline_demo import main as offline_main

    return offline_main()


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="onememory",
        description="OneMemory: a coding agent whose shared memory lives in Meko.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    offline = sub.add_parser(
        "offline-demo",
        help="deterministic offline demo: no keys, no network, not live Meko")
    offline.set_defaults(func=cmd_offline_demo)
    run = sub.add_parser("run", help="run one agent session")
    run.add_argument("--task", default=None, help="task text")
    run.add_argument("--task-file", default=None, help="file holding the task text")
    run.add_argument("--project", required=True, help="project directory to copy")
    run.add_argument("--mode", required=True, choices=["learn", "recall"])
    run.add_argument("--datapack", default=DEFAULT_DATAPACK_ID,
                     help="Meko datapack id")
    run.add_argument("--workdir", required=True,
                     help="fresh working copy of --project (created/overwritten)")
    run.add_argument("--report", default=None, help="write the JSON report here")
    run.add_argument("--standards-file", default=None,
                     help="standards.md to store/upload in learn mode "
                          "(default: standards.md inside the project, if present)")
    run.add_argument("--learn-artifact-hash", default=None,
                     help="content_hash of the learn session decision log; "
                          "recall mode fetches it with artifact_get")
    run.add_argument("--title-prefix", default="OneMemory session",
                     help="prefix for the Meko conversation title")
    run.set_defaults(func=cmd_run)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
