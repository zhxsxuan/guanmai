"""Order pre-validation: cutoff time, stock checks.

Minimum-order-amount validation is delegated to the Guanmai API – its
error response is parsed and surfaced by the improved error-handling in
``task_service._submit_for_customer``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

# Beijing timezone (UTC+8)
_TZ_CN = timezone(timedelta(hours=8))


@dataclass
class ValidationResult:
    """Aggregated pre-check outcome."""

    ok: bool = True
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def merge(self, other: "ValidationResult") -> None:
        self.warnings.extend(other.warnings)
        self.errors.extend(other.errors)
        if other.errors:
            self.ok = False


# ── Cutoff-time validation ───────────────────────────────────────────


def check_cutoff_time(
    service_time: dict,
    now: datetime | None = None,
) -> ValidationResult:
    """Check whether *now* falls inside the ordering window.

    ``service_time`` is one element returned by
    ``/product/station_service_time/list/1.0``.

    ``order_time_limit`` format (from API)::

        {
            "start": "06:00",
            "end":   "23:00",
            "e_span_time": 0   # 0 = same day, 1 = next day
        }

    Returns a :class:`ValidationResult` with errors if outside the
    window, or warnings if within the last 30 minutes.
    """
    result = ValidationResult()
    otl = service_time.get("order_time_limit")
    if not otl:
        return result  # no limit configured → always open

    start_str: str = otl.get("start", "00:00")
    end_str: str = otl.get("end", "23:59")
    e_span: int = int(otl.get("e_span_time", 0))

    if now is None:
        now = datetime.now(_TZ_CN)
    else:
        now = now.astimezone(_TZ_CN)

    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    sh, sm = (int(x) for x in start_str.split(":"))
    eh, em = (int(x) for x in end_str.split(":"))

    window_start = today.replace(hour=sh, minute=sm)
    window_end = today.replace(hour=eh, minute=em) + timedelta(days=e_span)

    # Special case: start == end and e_span == 1  →  24-hour window
    if start_str == end_str and e_span == 1:
        return result  # always open

    config_name = service_time.get("time_config_name", "")

    if now < window_start or now > window_end:
        result.ok = False
        result.errors.append(
            f"当前时间不在运营下单窗口内 "
            f"({start_str} ~ {'次日' if e_span else ''}{end_str})，"
            f"运营时间：{config_name}"
        )
    elif (window_end - now) < timedelta(minutes=30):
        minutes_left = int((window_end - now).total_seconds() // 60)
        result.warnings.append(
            f"距离截单时间仅剩 {minutes_left} 分钟 "
            f"(截止 {'次日' if e_span else ''}{end_str})，"
            f"运营时间：{config_name}"
        )

    return result


# ── Stock validation ─────────────────────────────────────────────────


def check_stock(
    products: list[dict],
    sku_details: dict[str, dict],
) -> ValidationResult:
    """Compare ordered quantities with available stock.

    Args:
        products: ``[{"sku_id": "...", "count": 5}, ...]``
        sku_details: ``{sku_id: {sku_name, stock_type, sale_stock_count, ...}}``
            Typically built from ``list_customer_skus``.

    Only SKUs with ``stock_type == 1`` (stock-managed) are checked.
    """
    result = ValidationResult()
    for p in products:
        sku_id = str(p.get("sku_id", ""))
        count = float(p.get("count", 0))
        detail = sku_details.get(sku_id)
        if detail is None:
            continue

        stock_type = detail.get("stock_type", 0)
        if stock_type != 1:
            continue  # no stock management for this SKU

        available = float(detail.get("sale_stock_count", 0))
        sku_name = detail.get("sku_name", sku_id)

        if available <= 0:
            result.warnings.append(
                f"「{sku_name}」库存为 0，下单可能失败"
            )
        elif count > available:
            result.warnings.append(
                f"「{sku_name}」库存不足：需 {count}，剩余 {available}"
            )

    return result


# ── Default receive time ─────────────────────────────────────────────


def compute_default_receive_time(
    service_time: dict,
    target_date: str | None = None,
    now: datetime | None = None,
) -> tuple[str, str]:
    """Compute sensible default receive_begin / receive_end.

    If *target_date* is provided (e.g. ``"2026-02-28"``), use it.
    Otherwise fall back to the next day.

    The time window is derived from ``receive_time_limit``.
    """
    if now is None:
        now = datetime.now(_TZ_CN)

    rtl = service_time.get("receive_time_limit", {})
    recv_start = rtl.get("start", "06:00")
    recv_end = rtl.get("end", "22:00")
    s_span = int(rtl.get("s_span_time", 1))
    e_span = int(rtl.get("e_span_time", 1))

    if target_date:
        base = datetime.strptime(target_date, "%Y-%m-%d")
    else:
        # Default to next day
        base = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)

    # Apply span offsets
    sh, sm = (int(x) for x in recv_start.split(":"))
    eh, em = (int(x) for x in recv_end.split(":"))

    begin_dt = base.replace(hour=sh, minute=sm, second=0, microsecond=0)
    end_dt = base.replace(hour=eh, minute=em, second=0, microsecond=0)

    # If receive window spans to next day(s)
    if e_span > s_span:
        end_dt += timedelta(days=(e_span - s_span))

    return (
        begin_dt.strftime("%Y-%m-%d %H:%M:%S"),
        end_dt.strftime("%Y-%m-%d %H:%M:%S"),
    )
