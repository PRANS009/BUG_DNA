"""Bundled Demo Project fixtures: Order CSV Exporter (never executes arbitrary code)."""

from collections.abc import Callable


def _format_qty_safe(qty: int | None) -> str:
    return "" if qty is None else str(qty)


def export_orders_historical_bad(
    orders: list[dict], *, mode: str = "single", trim_headers: bool = False
) -> str:
    """Historical v1.0-bad: single-order export treated 0 as falsy/blank."""
    lines = ["sku,quantity"]
    for row in orders:
        sku = str(row.get("sku", "")).strip()
        qty = str(row.get("quantity") or "")
        lines.append(f"{sku},{qty}")
    return "\n".join(lines) + "\n"


def export_orders_baseline(
    orders: list[dict], *, mode: str = "single", trim_headers: bool = False
) -> str:
    """Baseline v1.4.2-fix: preserves 0 as '0' and None as blank ''."""
    header = "sku,quantity" if trim_headers else "sku, quantity"
    lines = [header]
    for row in orders:
        sku = str(row.get("sku", "")).strip()
        qty = _format_qty_safe(row.get("quantity"))
        lines.append(f"{sku},{qty}")
    return "\n".join(lines) + "\n"


def export_orders_broken_bulk(
    orders: list[dict], *, mode: str = "single", trim_headers: bool = False
) -> str:
    """Candidate PR #47 (broken): new bulk path treats 0 as falsy/missing."""
    if mode != "bulk":
        return export_orders_baseline(orders, mode=mode, trim_headers=trim_headers)
    lines = ["sku,quantity"]
    for row in orders:
        sku = str(row.get("sku", "")).strip()
        # Bug reintroduced in new bulk-export path: `0 or ""` evaluates to ""
        qty = str(row.get("quantity") or "")
        lines.append(f"{sku},{qty}")
    return "\n".join(lines) + "\n"


def export_orders_fixed_bulk(
    orders: list[dict], *, mode: str = "single", trim_headers: bool = False
) -> str:
    """Candidate PR #47 (fixed): bulk path distinguishes 0 from None."""
    if mode != "bulk":
        return export_orders_baseline(orders, mode=mode, trim_headers=trim_headers)
    lines = ["sku,quantity"]
    for row in orders:
        sku = str(row.get("sku", "")).strip()
        qty = _format_qty_safe(row.get("quantity"))
        lines.append(f"{sku},{qty}")
    return "\n".join(lines) + "\n"


def export_orders_unrelated_change(
    orders: list[dict], *, mode: str = "single", trim_headers: bool = True
) -> str:
    """Candidate PR #48 (unrelated): trims SKU/header whitespace without breaking zero qty."""
    return export_orders_baseline(orders, mode=mode, trim_headers=trim_headers)


DEMO_ORDERS = [
    {"sku": "SKU-101", "quantity": 0},
    {"sku": "SKU-102", "quantity": None},
]


def run_order_export_behavioral_check(
    exporter: Callable[..., str], *, mode: str = "bulk"
) -> dict:
    """Run the behavioral regression check through the public export entry point."""
    expected_csv = "sku,quantity\nSKU-101,0\nSKU-102,\n"
    actual_csv = exporter(DEMO_ORDERS, mode=mode)
    rows = [line.split(",") for line in actual_csv.strip().splitlines()[1:]]
    actual_zero_cell = rows[0][1] if len(rows) > 0 and len(rows[0]) > 1 else ""
    actual_none_cell = rows[1][1] if len(rows) > 1 and len(rows[1]) > 1 else ""

    if actual_zero_cell == "0" and actual_none_cell == "":
        return {
            "status": "passed",
            "mode": mode,
            "entry_point": f"export_orders(orders, mode={mode!r})",
            "expected_cell": '"0" (and blank for missing)',
            "actual_cell": '"0" (and blank for missing)',
            "expected_output": expected_csv,
            "actual_output": actual_csv,
            "reason": f"Public entry point export_orders(..., mode={mode!r}) preserved zero quantity as '0' and missing quantity as blank.",
        }
    return {
        "status": "failed",
        "mode": mode,
        "entry_point": f"export_orders(orders, mode={mode!r})",
        "expected_cell": '"0"',
        "actual_cell": '"" (blank)' if actual_zero_cell == "" else repr(actual_zero_cell),
        "expected_output": expected_csv,
        "actual_output": actual_csv,
        "reason": f"AssertionError: SKU-101 quantity cell expected '0', got {actual_zero_cell!r} via export_orders(..., mode={mode!r}).",
    }
