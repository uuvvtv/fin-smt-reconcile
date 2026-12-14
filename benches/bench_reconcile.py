"""Synthetic benchmark for cross-page grid normalization and SMT reconciliation."""

from __future__ import annotations

from decimal import Decimal
import time

from fin_smt_reconcile.parser import clean_cross_page_grid, parse_grid_matrix


def build_synthetic_grid(num_rows: int = 250, num_numeric_cols: int = 5) -> list[list[str]]:
    header = ["Line Item"] + [f"FY{20 + c}" for c in range(num_numeric_cols - 1)] + ["Total"]
    rows: list[list[str]] = [header]
    col_sums = [Decimal("0.00") for _ in range(num_numeric_cols)]

    for r in range(num_rows):
        if r > 0 and r % 40 == 0:
            rows.append(["(Continued from previous page)"] + [""] * num_numeric_cols)
            rows.append(list(header))

        vals = [Decimal(f"{(r + 1) * (c + 1)}.25") for c in range(num_numeric_cols - 1)]
        row_total = sum(vals, Decimal("0.00"))
        full_vals = vals + [row_total]
        for idx, val in enumerate(full_vals):
            col_sums[idx] += val
        formatted = [f"{v:,.2f}" for v in full_vals]
        rows.append([f"Account_{r:04d}"] + formatted)

    rows.append(["Total"] + [f"{s:,.2f}" for s in col_sums])
    return rows


def main() -> None:
    raw_grid = build_synthetic_grid()

    t0 = time.perf_counter()
    cleaned = clean_cross_page_grid(raw_grid, header_rows=1)
    matrix = parse_grid_matrix(cleaned[1:], label_cols=1)
    t_parse_ms = (time.perf_counter() - t0) * 1000.0
    print(f"Cleaned & parsed {len(matrix)}x{len(matrix[0])} schedule in {t_parse_ms:.2f} ms")

    try:
        from fin_smt_reconcile import MatrixReconciler

        reconciler = MatrixReconciler(tolerance="0.01")
        t1 = time.perf_counter()
        report = reconciler.reconcile_cross_footing(matrix)
        t_solve_ms = (time.perf_counter() - t1) * 1000.0
        print(f"Z3 SMT reconciliation: consistent={report.is_consistent} in {t_solve_ms:.2f} ms")
    except ImportError as exc:
        print(f"Skipping Z3/Rust phase (optional runtime dependency missing): {exc}")


if __name__ == "__main__":
    main()
