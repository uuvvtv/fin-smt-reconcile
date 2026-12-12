from dataclasses import dataclass
from decimal import Decimal
from typing import Sequence
import z3

from fin_smt_reconcile.parser import parse_grid_matrix


@dataclass
class CellAnomaly:
    row: int
    col: int
    observed: Decimal
    repaired: Decimal


@dataclass
class ReconciliationReport:
    is_consistent: bool
    anomalies: list[CellAnomaly]
    repaired_matrix: list[list[Decimal]]


class MatrixReconciler:
    """
    Encodes 2D financial schedules (with row subtotals and column totals) into
    a Z3 SMT optimization model to isolate and repair OCR / LLM extraction drift.
    """

    def __init__(self, tolerance: str = "0.01") -> None:
        self.tolerance = z3.RealVal(tolerance)

    def reconcile_cross_footing(
        self,
        matrix: list[list[Decimal]],
        row_total_col: int = -1,
        col_total_row: int = -1,
        *,
        confidence_weights: Sequence[Sequence[int]] | None = None,
        locked_cells: set[tuple[int, int]] | None = None,
    ) -> ReconciliationReport:
        rows = len(matrix)
        cols = len(matrix[0])
        r_tot = row_total_col if row_total_col >= 0 else cols + row_total_col
        c_tot = col_total_row if col_total_row >= 0 else rows + col_total_row
        locked = locked_cells or set()

        if confidence_weights is not None:
            if len(confidence_weights) != rows or any(len(r) != cols for r in confidence_weights):
                raise ValueError("confidence_weights shape must match matrix dimensions")

        opt = z3.Optimize()
        vars_grid: list[list[z3.ArithRef]] = [
            [z3.Real(f"cell_{r}_{c}") for c in range(cols)] for r in range(rows)
        ]

        # Hard accounting invariants: horizontal row sums
        for r in range(rows):
            lhs = z3.Sum([vars_grid[r][c] for c in range(cols) if c != r_tot])
            rhs = vars_grid[r][r_tot]
            opt.add(lhs - rhs <= self.tolerance)
            opt.add(rhs - lhs <= self.tolerance)

        # Hard accounting invariants: vertical column sums
        for c in range(cols):
            lhs = z3.Sum([vars_grid[r][c] for r in range(rows) if r != c_tot])
            rhs = vars_grid[c_tot][c]
            opt.add(lhs - rhs <= self.tolerance)
            opt.add(rhs - lhs <= self.tolerance)

        # Observations: hard-pin locked cells, otherwise minimize weighted perturbation
        for r in range(rows):
            for c in range(cols):
                obs = z3.RealVal(str(matrix[r][c]))
                if (r, c) in locked:
                    opt.add(vars_grid[r][c] == obs)
                else:
                    weight = int(confidence_weights[r][c]) if confidence_weights is not None else 1
                    opt.add_soft(vars_grid[r][c] == obs, weight=max(1, weight))

        if opt.check() != z3.sat:
            raise ValueError("Accounting invariants are structurally unsatisfiable")

        model = opt.model()
        anomalies: list[CellAnomaly] = []
        repaired: list[list[Decimal]] = []

        for r in range(rows):
            out_row: list[Decimal] = []
            for c in range(cols):
                val_str = model[vars_grid[r][c]].as_decimal(6).rstrip("?")
                rep_dec = Decimal(val_str).quantize(Decimal("0.01"))
                obs_dec = matrix[r][c].quantize(Decimal("0.01"))
                if rep_dec != obs_dec:
                    anomalies.append(
                        CellAnomaly(row=r, col=c, observed=obs_dec, repaired=rep_dec)
                    )
                out_row.append(rep_dec)
            repaired.append(out_row)

        return ReconciliationReport(
            is_consistent=(len(anomalies) == 0),
            anomalies=anomalies,
            repaired_matrix=repaired,
        )

    def reconcile_raw_grid(
        self,
        grid: Sequence[Sequence[str]],
        *,
        label_cols: int = 1,
        row_total_col: int = -1,
        col_total_row: int = -1,
        empty_as_zero: bool = True,
        confidence_weights: Sequence[Sequence[int]] | None = None,
        locked_cells: set[tuple[int, int]] | None = None,
    ) -> ReconciliationReport:
        """Parse string cells (including bracketed negatives) and run SMT reconciliation."""
        matrix = parse_grid_matrix(
            grid,
            label_cols=label_cols,
            empty_as_zero=empty_as_zero,
        )
        return self.reconcile_cross_footing(
            matrix,
            row_total_col=row_total_col,
            col_total_row=col_total_row,
            confidence_weights=confidence_weights,
            locked_cells=locked_cells,
        )
