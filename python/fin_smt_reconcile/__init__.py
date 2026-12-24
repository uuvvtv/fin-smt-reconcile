from fin_smt_reconcile.parser import (
    clean_cross_page_grid,
    parse_accounting_decimal,
    parse_grid_matrix,
)

__all__ = [
    "SpatialTableIndex",
    "TextSpan",
    "CellAnomaly",
    "MatrixReconciler",
    "ReconciliationReport",
    "UnsatConflictError",
    "clean_cross_page_grid",
    "parse_accounting_decimal",
    "parse_grid_matrix",
    "reconcile_balance_sheet",
    "reconcile_cash_flow",
]


def __getattr__(name: str):
    if name in ("SpatialTableIndex", "TextSpan"):
        from fin_smt_reconcile import _core

        return getattr(_core, name)
    if name in ("CellAnomaly", "MatrixReconciler", "ReconciliationReport", "UnsatConflictError"):
        from fin_smt_reconcile import solver

        return getattr(solver, name)
    if name in ("reconcile_balance_sheet", "reconcile_cash_flow"):
        from fin_smt_reconcile import rules

        return getattr(rules, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
