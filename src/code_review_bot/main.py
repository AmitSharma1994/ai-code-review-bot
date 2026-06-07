"""CLI entry point.

Examples:
  python -m code_review_bot.main run --repo https://github.com/org/app.git --branch main
  python -m code_review_bot.main run --repo ./local --no-open-pr
  python -m code_review_bot.main worker
  python -m code_review_bot.main api
"""
from __future__ import annotations

import argparse
import sys
from typing import Optional

from .core.config import get_settings
from .core.logging import configure_logging, get_logger
from .models import ReviewRequest
from .orchestrator import run_pipeline_sync, review_result_to_json

log = get_logger(__name__)


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="code-review-bot")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="Run a single review synchronously")
    r.add_argument("--repo", required=True, help="Git URL or local path")
    r.add_argument("--branch", default="main")
    r.add_argument("--auto-fix", dest="auto_fix", action="store_true", default=True)
    r.add_argument("--no-auto-fix", dest="auto_fix", action="store_false")
    r.add_argument("--open-pr", dest="open_pr", action="store_true", default=True)
    r.add_argument("--no-open-pr", dest="open_pr", action="store_false")
    r.add_argument("--incremental", dest="incremental", action="store_true", default=True)
    r.add_argument("--base-sha", default=None)
    r.add_argument("--email", action="append", default=[], help="Recipient (repeatable)")
    r.add_argument("--human-approval", action="store_true", default=False)
    r.add_argument("--out", default=None, help="Write result JSON here")

    sub.add_parser("worker", help="Start a Celery worker")
    sub.add_parser("api", help="Start the FastAPI server (uvicorn)")
    return p


def cli(argv: Optional[list[str]] = None) -> int:
    settings = get_settings()
    configure_logging(level=settings.log_level)
    args = _build_parser().parse_args(argv)

    if args.cmd == "run":
        request = ReviewRequest(
            repo_url=args.repo,
            branch=args.branch,
            auto_fix=args.auto_fix,
            open_pr=args.open_pr,
            incremental=args.incremental,
            base_sha=args.base_sha,
            notify_emails=args.email,
            human_approval=args.human_approval,
        )
        result = run_pipeline_sync(request)
        out = review_result_to_json(result)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as fh:
                fh.write(out)
            print(f"Result written to {args.out}")
        else:
            print(out)
        return 0 if result.success else 2

    if args.cmd == "worker":
        # Exec celery worker in-process
        from .workers.celery_app import celery_app
        celery_app.worker_main(argv=["worker", "--loglevel=INFO", "--concurrency=4"])
        return 0

    if args.cmd == "api":
        import uvicorn
        uvicorn.run("code_review_bot.api.app:app", host="0.0.0.0", port=8080, reload=False)
        return 0

    return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(cli())
