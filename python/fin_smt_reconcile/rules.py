"""Pre-built Z3 accounting identity rules for financial statements."""

from __future__ import annotations

from decimal import Decimal
import z3


def _solve_linear_identity(
    terms: list[tuple[str, Decimal, int]],
    rhs_term: tuple[str, Decimal, int],
    *,
    tolerance: str = "0.01",
) -> dict[str, Decimal]:
    opt = z3.Optimize()
    opt.set(priority="lex")
    tol = z3.RealVal(tolerance)
    lhs_vars = [z3.Real(name) for name, _, _ in terms]
    rhs_var = z3.Real(rhs_term[0])

    lhs_sum = z3.Sum(lhs_vars)
    opt.add(lhs_sum - rhs_var <= tol)
    opt.add(rhs_var - lhs_sum <= tol)

    residual = z3.Real("identity_residual")
    opt.add(residual >= lhs_sum - rhs_var, residual >= rhs_var - lhs_sum, residual >= 0)

    for var, observed, weight in list(zip(lhs_vars, [v for _, v, _ in terms], [w for _, _, w in terms])) + [
        (rhs_var, rhs_term[1], rhs_term[2])
    ]:
        opt.add_soft(var == z3.RealVal(str(observed)), weight=max(1, weight))

    # Drive identity residual to zero among equal-sparsity repairs instead of
    # landing on the tolerance boundary (e.g. 20.01 instead of 20.00).
    opt.minimize(residual)

    if opt.check() != z3.sat:
        raise ValueError("Accounting identity constraints are unsatisfiable")

    model = opt.model()
    result: dict[str, Decimal] = {}
    for (name, _, _), var in zip(terms + [rhs_term], lhs_vars + [rhs_var]):
        val_str = model[var].as_decimal(6).rstrip("?")
        result[name] = Decimal(val_str).quantize(Decimal("0.01"))
    return result


def reconcile_balance_sheet(
    assets: Decimal,
    liabilities: Decimal,
    equity: Decimal,
    *,
    tolerance: str = "0.01",
    weights: tuple[int, int, int] = (1, 1, 1),
) -> dict[str, Decimal]:
    """Verify and repair the balance sheet equation: Assets = Liabilities + Equity."""
    return _solve_linear_identity(
        [("liabilities", liabilities, weights[1]), ("equity", equity, weights[2])],
        ("assets", assets, weights[0]),
        tolerance=tolerance,
    )


def reconcile_cash_flow(
    operating: Decimal,
    investing: Decimal,
    financing: Decimal,
    net_change: Decimal,
    *,
    tolerance: str = "0.01",
    weights: tuple[int, int, int, int] = (1, 1, 1, 2),
) -> dict[str, Decimal]:
    """Verify and repair cash flow identity: CFO + CFI + CFF = NetChange."""
    return _solve_linear_identity(
        [
            ("operating", operating, weights[0]),
            ("investing", investing, weights[1]),
            ("financing", financing, weights[2]),
        ],
        ("net_change", net_change, weights[3]),
        tolerance=tolerance,
    )
