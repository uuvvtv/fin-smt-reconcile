from dataclasses import dataclass
from decimal import Decimal
import json
from typing import Any, Sequence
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

    def to_dict(self) -> dict[str, Any]:
        return {
            "is_consistent": self.is_consistent,
            "anomaly_count": len(self.anomalies),
            "anomalies": [
                {
                    "row": a.row,
                    "col": a.col,
                    "observed": str(a.observed),
                    "repaired": str(a.repaired),
                    "delta": str(a.repaired - a.observed),
                }
                for a in self.anomalies
            ],
            "repaired_matrix": [[str(v) for v in row] for row in self.repaired_matrix],
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent)


class MatrixReconciler:
    """
    Encodes 2D financial schedules (with row subtotals and column totals) into
    a Z3 SMT optimization model to isolate and repair OCR / LLM extraction drift.
    """

    def __init__(self, tolerance: str = "0.01", *, scale_with_lines: bool = False) -> None:
        self._base_tolerance = Decimal(tolerance)
        self.tolerance = z3.RealVal(tolerance)
        self.scale_with_lines = scale_with_lines

    def _effective_tolerance(self, line_count: int) -> z3.RatNumRef:
        if not self.scale_with_lines or line_count <= 1:
            return self.tolerance
        # Allow +/- 0.5x base tolerance per summand when reconciling rounded million-unit schedules
        scaled = self._base_tolerance + (Decimal("0.5") * self._base_tolerance * Decimal(line_count - 1))
        return z3.RealVal(str(scaled))

    def reconcile_cross_footing(
        self,
        matrix: list[list[Decimal]],
        row_total_col: int = -1,
        col_total_row: int = -1,
        *,
        confidence_weights: Sequence[Sequence[int]] | None = None,
        locked_cells: set[tuple[int, int]] | None = None,
    ) -> ReconciliationReport:
        if not matrix or not matrix[0]:
            raise ValueError("Cannot reconcile an empty matrix")
        rows = len(matrix)
        cols = len(matrix[0])
        if any(len(row) != cols for row in matrix):
            raise ValueError("All rows in matrix must have equal column count")
        if rows < 2 or cols < 2:
            raise ValueError("Matrix must contain at least 2 rows and 2 columns for cross-footing")

        r_tot = row_total_col if row_total_col >= 0 else cols + row_total_col
        c_tot = col_total_row if col_total_row >= 0 else rows + col_total_row
        if not (0 <= r_tot < cols) or not (0 <= c_tot < rows):
            raise ValueError("row_total_col or col_total_row out of bounds")
        locked = locked_cells or set()

        if confidence_weights is not None:
            if len(confidence_weights) != rows or any(len(r) != cols for r in confidence_weights):
                raise ValueError("confidence_weights shape must match matrix dimensions")

        opt = z3.Optimize()
        opt.set(priority="lex")
        vars_grid: list[list[z3.ArithRef]] = [
            [z3.Real(f"cell_{r}_{c}") for c in range(cols)] for r in range(rows)
        ]
        row_tol = self._effective_tolerance(cols - 1)
        col_tol = self._effective_tolerance(rows - 1)
        residuals: list[z3.ArithRef] = []

        # Hard accounting invariants: horizontal row sums
        for r in range(rows):
            lhs = z3.Sum([vars_grid[r][c] for c in range(cols) if c != r_tot])
            rhs = vars_grid[r][r_tot]
            opt.add(lhs - rhs <= row_tol)
            opt.add(rhs - lhs <= row_tol)
            res = z3.Real(f"res_row_{r}")
            opt.add(res >= lhs - rhs, res >= rhs - lhs, res >= 0)
            residuals.append(res)

        # Hard accounting invariants: vertical column sums
        for c in range(cols):
            lhs = z3.Sum([vars_grid[r][c] for r in range(rows) if r != c_tot])
            rhs = vars_grid[c_tot][c]
            opt.add(lhs - rhs <= col_tol)
            opt.add(rhs - lhs <= col_tol)
            res = z3.Real(f"res_col_{c}")
            opt.add(res >= lhs - rhs, res >= rhs - lhs, res >= 0)
            residuals.append(res)

        # Priority 1: keep locked cells exact and minimize weighted count of perturbed cells
        for r in range(rows):
            for c in range(cols):
                obs = z3.RealVal(str(matrix[r][c]))
                if (r, c) in locked:
                    opt.add(vars_grid[r][c] == obs)
                else:
                    weight = int(confidence_weights[r][c]) if confidence_weights is not None else 1
                    opt.add_soft(vars_grid[r][c] == obs, weight=max(1, weight))

        # Priority 2: among equal-sparsity repairs, drive equation residuals to zero
        # instead of landing on the tolerance boundary (e.g. 80.01 instead of 80.00).
        opt.minimize(z3.Sum(residuals))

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
