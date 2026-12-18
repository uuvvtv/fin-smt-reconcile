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
    "clean_cross_page_grid",
    "parse_accounting_decimal",
    "parse_grid_matrix",
]


def __getattr__(name: str):
    if name in ("SpatialTableIndex", "TextSpan"):
        from fin_smt_reconcile import _core

        return getattr(_core, name)
    if name in ("CellAnomaly", "MatrixReconciler", "ReconciliationReport"):
        from fin_smt_reconcile import solver

        return getattr(solver, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
