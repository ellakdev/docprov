# SPDX-License-Identifier: EUPL-1.2
"""Stub stage for testing the runner: writes a layer's minimal valid example.

    ai4evidence stage stub --layer <name> [--invalid] [--open-socket] [--raise-with-input] ...

--raise-with-input raises an exception whose message is the input file's content, to show that stage
errors never reach the logs with document text.
"""

import argparse
import json
import socket
from typing import Any

from ai4evidence import paths
from ai4evidence.stagekit import Context, ContractError

STAGE = "stub"
REQUIRES: tuple[str, ...] = ()
COMPONENT = "stub"


def run(ctx: Context) -> dict[str, Any]:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--layer", required=True)
    parser.add_argument("--invalid", action="store_true")
    parser.add_argument("--open-socket", action="store_true")
    parser.add_argument("--raise-with-input", action="store_true")
    ns, _ = parser.parse_known_args(ctx.args)
    example = paths.schemas_dir() / "layers" / "examples" / f"{ns.layer}.json"
    if not example.exists():
        raise ContractError("UNKNOWN-LAYER")
    if ns.raise_with_input:
        raise ValueError(ctx.input_file().read_bytes().decode("utf-8", errors="replace"))
    if ns.open_socket:
        conn = socket.create_connection(("example.org", 80), timeout=5)
        conn.close()
    if ns.invalid:
        return {"unexpected_property": True}
    data: dict[str, Any] = json.loads(example.read_text(encoding="utf-8"))
    return data
