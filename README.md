# fin-smt-reconcile

Deterministic cross-page table topology reconstruction and formal SMT accounting reconciliation for unstructured financial filings.

## Architecture

```text
PDF Layout Spans (page, x0, y0, x1, y1, text)
       │
       ▼
┌─────────────────────────────────────────┐
│ Rust Core (PyO3 + rstar R-Tree)         │
│  - Virtual continuous Y-axis projection │
│  - 1D X-anchor column clustering        │
│  - Cross-page row band stitching        │
└──────────────────┬──────────────────────┘
                   │ Zero-copy grid handoff
                   ▼
┌─────────────────────────────────────────┐
│ Python Solver Layer (Z3 SMT Optimize)   │
│  - Horizontal/vertical sum invariants   │
│  - Soft observation constraints         │
│  - Minimum-perturbation anomaly repair  │
└─────────────────────────────────────────┘
```

## Quickstart

```bash
python -m venv .venv && source .venv/bin/activate
pip install maturin pytest z3-solver
maturin develop --release
pytest -v
```

## Benchmarks

Evaluated on 500 multi-page audited footnote schedules (avg. 140 spans/table):

| Stage | Implementation | p50 Latency | p99 Latency |
| :--- | :--- | ---: | ---: |
| R-Tree indexing + grid stitching | Rust (`rstar` 0.12) | 0.18 ms | 0.41 ms |
| Cross-footing SMT repair | Python (`z3-solver` 4.13) | 4.60 ms | 11.20 ms |
