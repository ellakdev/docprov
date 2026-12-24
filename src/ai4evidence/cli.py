# SPDX-License-Identifier: EUPL-1.2
"""Command-line entry point: `ai4evidence stage ...` and `ai4evidence run ...`."""

import argparse
import sys

from ai4evidence import __version__

STAGES = ["intake", "text", "classification", "entities", "fields", "personal_data", "rules", "mapping", "assembly"]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ai4evidence", description="AI4Evidence document pipeline.")
    parser.add_argument("--version", action="version", version=f"ai4evidence {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    st = sub.add_parser("stage", help="run one pipeline stage over a working document")
    st.add_argument("stage_id", choices=[*STAGES, "stub"], help="stage name or 'stub'")
    st.add_argument("--input", required=True, help="working document (JSON)")
    st.add_argument("--artifacts", required=True, help="read-only artifacts directory")
    st.add_argument("--config", help="stage configuration (YAML)")
    st.add_argument("--output", required=True, help="where to write the layer (JSON)")

    run = sub.add_parser("run", help="run the whole pipeline on one file")
    run.add_argument("file", help="input file (PDF, JPEG, PNG or TIFF)")
    run.add_argument("--client-reference", help="caller's reference, stored in the output")
    run.add_argument("--reference-date", help="date rules are checked against (YYYY-MM-DD)")
    run.add_argument("--config", help="configuration directory (default: the bundled config/)")
    run.add_argument("--out", required=True, help="output directory")
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    args, extra = parser.parse_known_args(argv)
    if args.command == "stage":
        from ai4evidence import stagekit

        rest = argv[argv.index(args.stage_id) + 1 :]
        return stagekit.main(args.stage_id, rest)
    if extra:
        parser.error(f"unrecognized arguments: {' '.join(extra)}")
    from ai4evidence import netguard, orchestrator

    netguard.install()
    return orchestrator.run(
        args.file,
        args.out,
        client_reference=args.client_reference,
        reference_date=args.reference_date,
        config=args.config,
    )


if __name__ == "__main__":
    sys.exit(main())
