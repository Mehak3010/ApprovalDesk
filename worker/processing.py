"""CPU-bound parsing and aggregation.

``parse_dispatch`` is the single entry point submitted to the process pool, so
it must stay at module top level (picklable) and take picklable arguments
(bytes, str). See the benchmark write-up for why this is CPU-bound and how it
behaves under threads vs processes.
"""

import csv
import io
import os
from collections import defaultdict
from decimal import Decimal, InvalidOperation

_AMOUNT_KEYS = ("amount", "total", "value", "gross")
_VENDOR_KEYS = ("vendor", "supplier", "company", "name")


def _to_decimal(value):
    if value is None:
        return Decimal("0")
    cleaned = str(value).strip().replace(",", "").replace("$", "").replace("₹", "")
    if not cleaned:
        return Decimal("0")
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return Decimal("0")


def _pick(row, keys):
    for key in keys:
        for candidate, value in row.items():
            if candidate and candidate.strip().lower() == key:
                return value
    return None


def parse_invoice_csv(data: bytes) -> dict:
    """Parse a CSV of invoices and aggregate by vendor.

    Real (not artificial) CPU work: per-row Decimal maths and a dict rollup.
    Neither releases the GIL, so this is exactly the kind of job threads cannot
    speed up.
    """
    reader = csv.DictReader(io.StringIO(data.decode("utf-8", errors="replace")))
    count = 0
    total = Decimal("0")
    by_vendor = defaultdict(lambda: {"count": 0, "total": Decimal("0")})

    for row in reader:
        amount = _to_decimal(_pick(row, _AMOUNT_KEYS))
        vendor = (_pick(row, _VENDOR_KEYS) or "unknown").strip()
        count += 1
        total += amount
        bucket = by_vendor[vendor]
        bucket["count"] += 1
        bucket["total"] += amount

    return {
        "rows": count,
        "total_amount": str(total),
        "vendor_count": len(by_vendor),
        "vendors": {
            name: {"count": v["count"], "total": str(v["total"])} for name, v in by_vendor.items()
        },
    }


def parse_dispatch(data: bytes, filename: str) -> dict:
    ext = os.path.splitext(filename or "")[1].lower()
    if ext == ".pdf":
        raise ValueError("PDF parsing is not implemented (documented limitation)")
    # .csv and .txt both go through the CSV parser.
    return parse_invoice_csv(data)
