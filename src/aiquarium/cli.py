"""Command-line interface for Aiquarium."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from aiquarium import __version__

DESCRIPTION = "Aiquarium - AI Village: an LLM-driven medieval village survival simulation."


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="aiquarium", description=DESCRIPTION)
    parser.add_argument("--version", action="version", version=f"aiquarium {__version__}")
    parser.add_subparsers(dest="command", metavar="command")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    parser.error(f"unknown command: {args.command}")
    return 2
