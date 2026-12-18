# SPDX-License-Identifier: EUPL-1.2
"""Command-line entry point."""

import subprocess
import sys

from ai4evidence.cli import build_parser


def test_help_lists_subcommands():
    r = subprocess.run([sys.executable, "-m", "ai4evidence", "--help"], capture_output=True, text=True, check=False)
    assert r.returncode == 0
    assert "stage" in r.stdout and "run" in r.stdout


def test_parser_knows_stage_ids():
    args = build_parser().parse_args(["stage", "entities", "--input", "a", "--artifacts", "b", "--output", "c"])
    assert args.stage_id == "entities"
