"""CLI entrypoint for batch JSON schedule reconciliation."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Sequence

from fin_smt_reconcile.parser import clean_cross_page_grid


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fin-smt",
        description="Reconcile financial tables and detect cross-footing drift via Z3 SMT.",
    )
    parser.add_argument(
        "input",
        help="Path to JSON file containing a 2D array of cell strings (or '-' for stdin).",
    )
    parser.add_argument(
        "--label-cols",
        type=int,
        default=1,
        help="Number of leading non-numeric label columns to strip (default: 1).",
    )
    parser.add_argument(
        "--header-rows",
        type=int,
        default=1,
        help="Header rows to preserve when --clean-pages is enabled (default: 1).",
    )
    parser.add_argument(
        "--clean-pages",
        action="store_true",
        help="Strip repeated page-break headers and continuation markers before solving.",
    )
    parser.add_argument(
        "--tolerance",
        default="0.01",
        help="Base rounding tolerance per sum invariant (default: 0.01).",
    )
    parser.add_argument(
        "--scale-with-lines",
        action="store_true",
        help="Scale rounding slack proportionally to summand count.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 2 when any anomaly is detected.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    raw_text = sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8")
    payload = json.loads(raw_text)
    if isinstance(payload, dict) and "grid" in payload:
        grid = payload["grid"]
    elif isinstance(payload, list):
        grid = payload
    else:
        print(json.dumps({"error": "Input JSON must be a 2D list or {'grid': ...}"}), file=sys.stderr)
        return 1

    if args.clean_pages:
        cleaned = clean_cross_page_grid(grid, header_rows=args.header_rows)
        grid = cleaned[args.header_rows :] if args.header_rows > 0 else cleaned

    from fin_smt_reconcile.solver import MatrixReconciler, UnsatConflictError

    try:
        reconciler = MatrixReconciler(
            tolerance=args.tolerance,
            scale_with_lines=args.scale_with_lines,
        )
        report = reconciler.reconcile_raw_grid(grid, label_cols=args.label_cols)
    except UnsatConflictError as exc:
        print(json.dumps({"error": str(exc), "unsat_core": exc.unsat_core}, indent=2), file=sys.stderr)
        return 1
    except ValueError as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    print(report.to_json())
    if args.strict and not report.is_consistent:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
