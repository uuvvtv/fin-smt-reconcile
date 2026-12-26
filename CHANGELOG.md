# Changelog

## Unreleased

- `fin-smt` CLI (`python -m fin_smt_reconcile`) for batch JSON schedule checks with `--clean-pages` and `--strict` exit code.
- Input decimal precision preservation (no longer rounds 3-4 decimal EPS/FX figures down to `0.01`).
- Minimal `unsat_core` conflict reporting (`UnsatConflictError`) using Z3 `assert_and_track`.
- Running Y-centroid row-band clustering, blank/non-finite span filtering, and exact X-anchor centroids in Rust.
- Parser cleanup for ISO currency prefixes (`USD`, `HK$`, `RMB`, etc.), bracketed footnote markers (`[1]`), spaced signs, trailing minus, zero-width spaces, and `(x)-` sign collisions.
- Balance sheet (`Assets = Liabilities + Equity`) and cash flow (`CFO + CFI + CFF = NetChange`) rule presets.

## 0.1.0

- Initial `rstar` R-Tree cross-page layout stitcher (`src/lib.rs`).
- Z3 `Optimize` 2D cross-footing reconciler and accounting decimal parser.
- Synthetic multi-page benchmark script and GitHub Actions CI.
