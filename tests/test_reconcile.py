from decimal import Decimal
import pytest
from fin_smt_reconcile import (
    MatrixReconciler,
    SpatialTableIndex,
    TextSpan,
    UnsatConflictError,
    clean_cross_page_grid,
    parse_accounting_decimal,
    parse_grid_matrix,
    reconcile_balance_sheet,
    reconcile_cash_flow,
)


def test_cross_page_stitching_and_smt_repair():
    # Simulate a financial schedule split across page 0 and page 1
    spans = [
        # Page 0: Line item 1 + Line item 2
        TextSpan(0, 40.0, 720.0, 140.0, 732.0, "Software IP"),
        TextSpan(0, 220.0, 721.0, 270.0, 732.0, "120.50"),
        TextSpan(0, 320.0, 720.5, 370.0, 732.0, "30.00"),
        TextSpan(0, 420.0, 721.0, 470.0, 732.0, "150.50"),

        TextSpan(0, 42.0, 745.0, 145.0, 757.0, "Patents"),
        TextSpan(0, 221.0, 746.0, 271.0, 757.0, "88.00"),  # Corrupted OCR: true value is 80.00
        TextSpan(0, 319.0, 745.0, 369.0, 757.0, "20.00"),
        TextSpan(0, 421.0, 745.5, 471.0, 757.0, "100.00"),

        # Page 1: Total row after page break
        TextSpan(1, 41.0, 85.0, 110.0, 97.0, "Total"),
        TextSpan(1, 220.5, 85.5, 270.5, 97.0, "200.50"),
        TextSpan(1, 320.0, 85.0, 370.0, 97.0, "50.00"),
        TextSpan(1, 420.0, 85.5, 470.0, 97.0, "250.50"),
    ]

    index = SpatialTableIndex(spans, page_stride=842.0)
    grid = index.reconstruct_grid(y_tol=4.0, x_col_tol=15.0)

    assert len(grid) == 3
    assert grid[2][0] == "Total"

    numeric_matrix = [[Decimal(cell) for cell in row[1:]] for row in grid]
    reconciler = MatrixReconciler(tolerance="0.01")
    report = reconciler.reconcile_cross_footing(numeric_matrix)

    assert not report.is_consistent
    assert len(report.anomalies) == 1
    assert report.anomalies[0].row == 1
    assert report.anomalies[0].col == 0
    assert report.anomalies[0].observed == Decimal("88.00")
    assert report.anomalies[0].repaired == Decimal("80.00")


def test_accounting_bracketed_negatives_and_commas():
    assert parse_accounting_decimal("(1,234.50)") == Decimal("-1234.50")
    assert parse_accounting_decimal("$(50.00)") == Decimal("-50.00")
    assert parse_accounting_decimal("($1,000.25)") == Decimal("-1000.25")
    assert parse_accounting_decimal("—") == Decimal("0.00")
    assert parse_accounting_decimal("") == Decimal("0.00")
    assert parse_accounting_decimal("\u200b1,\xa0234.50") == Decimal("1234.50")
    assert parse_accounting_decimal("\u221242.10") == Decimal("-42.10")
    assert parse_accounting_decimal("- 120.50") == Decimal("-120.50")
    assert parse_accounting_decimal("1,234.50-") == Decimal("-1234.50")
    assert parse_accounting_decimal("$950.00*") == Decimal("950.00")
    assert parse_accounting_decimal("USD 1,250.00 [1]") == Decimal("1250.00")
    assert parse_accounting_decimal("HK$ (300.50)") == Decimal("-300.50")

    with pytest.raises(ValueError):
        parse_accounting_decimal("(-50.00)")
    with pytest.raises(ValueError):
        parse_accounting_decimal("-50.00-")
    with pytest.raises(ValueError):
        parse_accounting_decimal("(100.00)-")

    grid = [
        ["Gross Revenue", "1,200.00", "300.00", "1,500.00"],
        ["Adjustments", "(150.00)", "(50.00)", "(200.00)"],
        ["Net Total", "1,050.00", "250.00", "1,300.00"],
    ]
    parsed = parse_grid_matrix(grid, label_cols=1)
    assert parsed == [
        [Decimal("1200.00"), Decimal("300.00"), Decimal("1500.00")],
        [Decimal("-150.00"), Decimal("-50.00"), Decimal("-200.00")],
        [Decimal("1050.00"), Decimal("250.00"), Decimal("1300.00")],
    ]


def test_raw_grid_reconciliation_with_bracketed_negatives():
    spans = [
        TextSpan(0, 40.0, 100.0, 140.0, 112.0, "Operating Inflow"),
        TextSpan(0, 220.0, 100.0, 280.0, 112.0, "1,200.00"),
        TextSpan(0, 320.0, 100.0, 370.0, 112.0, "300.00"),
        TextSpan(0, 420.0, 100.0, 480.0, 112.0, "1,500.00"),
        TextSpan(0, 40.0, 130.0, 140.0, 142.0, "Rebates"),
        TextSpan(0, 220.0, 130.0, 280.0, 142.0, "(158.00)"),  # OCR drift: true value is (150.00)
        TextSpan(0, 320.0, 130.0, 370.0, 142.0, "(50.00)"),
        TextSpan(0, 420.0, 130.0, 480.0, 142.0, "(200.00)"),
        TextSpan(1, 40.0, 80.0, 130.0, 92.0, "Net Total"),
        TextSpan(1, 220.0, 80.0, 280.0, 92.0, "1,050.00"),
        TextSpan(1, 320.0, 80.0, 370.0, 92.0, "250.00"),
        TextSpan(1, 420.0, 80.0, 480.0, 92.0, "1,300.00"),
    ]
    index = SpatialTableIndex(spans, page_stride=842.0)
    grid = index.reconstruct_grid(y_tol=4.0, x_col_tol=15.0)
    report = MatrixReconciler(tolerance="0.01").reconcile_raw_grid(grid)

    assert not report.is_consistent
    assert len(report.anomalies) == 1
    assert report.anomalies[0].row == 1
    assert report.anomalies[0].col == 0
    assert report.anomalies[0].observed == Decimal("-158.00")
    assert report.anomalies[0].repaired == Decimal("-150.00")


def test_clean_cross_page_grid_strips_repeated_headers_and_markers():
    raw_grid = [
        ["Line Item", "FY24", "FY25", "Total"],
        ["Cash", "100.00", "50.00", "150.00"],
        ["", "", "", ""],
        ["(Continued from previous page)", "", "", ""],
        ["Line  Item", "fy24", "FY25", "Total"],
        ["Receivables", "40.00", "10.00", "50.00"],
        ["Total", "140.00", "60.00", "200.00"],
    ]
    cleaned = clean_cross_page_grid(raw_grid, header_rows=1)
    assert cleaned == [
        ["Line Item", "FY24", "FY25", "Total"],
        ["Cash", "100.00", "50.00", "150.00"],
        ["Receivables", "40.00", "10.00", "50.00"],
        ["Total", "140.00", "60.00", "200.00"],
    ]


def test_confidence_weights_and_locked_cells_guide_repair():
    matrix = [
        [Decimal("88.00"), Decimal("20.00"), Decimal("100.00")],
        [Decimal("80.00"), Decimal("30.00"), Decimal("110.00")],
        [Decimal("160.00"), Decimal("50.00"), Decimal("210.00")],
    ]
    weights = [
        [1, 10, 10],
        [10, 10, 10],
        [10, 10, 10],
    ]
    report = MatrixReconciler(tolerance="0.01").reconcile_cross_footing(
        matrix,
        confidence_weights=weights,
        locked_cells={(0, 2), (2, 0), (2, 2)},
    )
    assert not report.is_consistent
    assert len(report.anomalies) == 1
    assert (report.anomalies[0].row, report.anomalies[0].col) == (0, 0)
    assert report.anomalies[0].repaired == Decimal("80.00")


def test_matrix_validation_and_scaled_rounding_slack():
    with pytest.raises(ValueError):
        MatrixReconciler().reconcile_cross_footing([])

    with pytest.raises(ValueError):
        MatrixReconciler().reconcile_cross_footing([[Decimal("1.00"), Decimal("2.00")]])

    # Simulated million-dollar rounded table with 0.02 cumulative drift across 4 rows
    rounded_matrix = [
        [Decimal("10.00"), Decimal("20.00"), Decimal("30.00")],
        [Decimal("10.00"), Decimal("20.00"), Decimal("30.00")],
        [Decimal("10.00"), Decimal("20.00"), Decimal("30.00")],
        [Decimal("10.00"), Decimal("20.00"), Decimal("30.00")],
        [Decimal("40.02"), Decimal("80.00"), Decimal("120.02")],
    ]
    report = MatrixReconciler(tolerance="0.01", scale_with_lines=True).reconcile_cross_footing(
        rounded_matrix
    )
    assert report.is_consistent


def test_balance_sheet_and_cash_flow_statement_identities():
    bs = reconcile_balance_sheet(
        assets=Decimal("500.00"),
        liabilities=Decimal("320.00"),
        equity=Decimal("180.00"),
    )
    assert bs["assets"] == bs["liabilities"] + bs["equity"]

    cf = reconcile_cash_flow(
        operating=Decimal("140.00"),
        investing=Decimal("-60.00"),
        financing=Decimal("28.00"),  # drifted from 20.00
        net_change=Decimal("100.00"),
        weights=(5, 5, 1, 5),
    )
    assert cf["operating"] + cf["investing"] + cf["financing"] == cf["net_change"]
    assert cf["financing"] == Decimal("20.00")


def test_reconciliation_report_json_serialization():
    matrix = [
        [Decimal("10.00"), Decimal("20.00"), Decimal("30.00")],
        [Decimal("5.00"), Decimal("5.00"), Decimal("10.00")],
        [Decimal("15.00"), Decimal("25.00"), Decimal("40.00")],
    ]
    report = MatrixReconciler().reconcile_cross_footing(matrix)
    payload = report.to_dict()
    assert payload["is_consistent"] is True
    assert payload["anomaly_count"] == 0
    assert '"repaired_matrix"' in report.to_json()


def test_subcent_precision_preserved_and_unsat_core_diagnosis():
    eps_matrix = [
        [Decimal("1.234"), Decimal("2.345"), Decimal("3.579")],
        [Decimal("0.500"), Decimal("0.250"), Decimal("0.750")],
        [Decimal("1.734"), Decimal("2.595"), Decimal("4.329")],
    ]
    report = MatrixReconciler(tolerance="0.0001").reconcile_cross_footing(eps_matrix)
    assert report.is_consistent
    assert report.repaired_matrix[0][0] == Decimal("1.234")

    # Lock an inconsistent row so SMT must return minimal unsat core
    bad_matrix = [
        [Decimal("10.00"), Decimal("20.00"), Decimal("99.00")],
        [Decimal("5.00"), Decimal("5.00"), Decimal("10.00")],
        [Decimal("15.00"), Decimal("25.00"), Decimal("109.00")],
    ]
    with pytest.raises(UnsatConflictError) as exc_info:
        MatrixReconciler().reconcile_cross_footing(
            bad_matrix,
            locked_cells={(0, 0), (0, 1), (0, 2)},
        )
    assert "row_sum:0" in exc_info.value.unsat_core


def test_cli_end_to_end_json_schedule(tmp_path, capsys):
    from fin_smt_reconcile.cli import main

    schedule_file = tmp_path / "schedule.json"
    schedule_file.write_text(
        '[["Line Item","FY24","FY25","Total"],["Cash","100.00","50.00","150.00"],["Total","100.00","50.00","150.00"]]',
        encoding="utf-8",
    )
    rc = main([str(schedule_file), "--clean-pages", "--strict"])
    assert rc == 0
    captured = capsys.readouterr()
    assert '"is_consistent": true' in captured.out
