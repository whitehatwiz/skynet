"""Command-line entry point: ``python -m skynet <command>``."""

import argparse
import json
import platform
import sys
from collections.abc import Sequence
from typing import Any

from skynet import __version__

APP_NAME = "skynet"
EXECUTION_MODE = "local-foundation"


def build_health_report() -> dict[str, Any]:
    """Return the health report.

    ``runtime`` describes only whether this Python process can run the CLI.
    ``operational_readiness`` describes whether Skynet can do any market work,
    which it cannot: no market, strategy or broker component exists yet.
    """
    return {
        "application": {"name": APP_NAME, "version": __version__},
        "python_version": platform.python_version(),
        "execution_mode": EXECUTION_MODE,
        "runtime": {
            "status": "ready",
            "detail": "Python runtime and CLI are functional.",
        },
        "operational_readiness": {
            "status": "not_ready",
            "detail": "No market data, strategy or broker components are implemented.",
        },
        "market_data": {"status": "disconnected", "implemented": False},
        "strategy_engine": {"status": "unimplemented", "implemented": False},
        "broker_execution": {"status": "unimplemented", "implemented": False},
        "real_money_trading": {"enabled": False, "status": "disabled"},
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m skynet",
        description="Skynet command-line interface (Phase 0 foundation).",
    )
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    subparsers = parser.add_subparsers(dest="command", metavar="<command>", required=True)
    subparsers.add_parser(
        "health",
        help="print a JSON health report",
        description="Print a JSON health report. Exits 0 when the runtime is ready.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return the process exit code.

    Invalid or missing commands make argparse print an error to stderr and
    raise ``SystemExit(2)``.
    """
    args = build_parser().parse_args(argv)
    if args.command == "health":
        json.dump(build_health_report(), sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 0
    raise AssertionError(f"unhandled command: {args.command}")  # pragma: no cover


if __name__ == "__main__":
    raise SystemExit(main())
