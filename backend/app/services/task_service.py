"""Task service: business logic for order task CRUD and confirmation."""

import asyncio
import logging
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order_task import OrderTask, TaskStatus
from app.schemas.task import AIParseResult, TaskConfirm, TaskCreate, TaskUpdate

logger = logging.getLogger(__name__)

# ── Guanmai API error code mapping ───────────────────────────────────

_ERROR_3401_SUBTYPES: dict[int, str] = {
    13: "授信超额",
    14: "欠款未结清",
    15: "财务状态冻结",
    16: "先款后货用户，余额不足",
    17: "未开放下单（截单时间已过或商户未审核）",
}


def _parse_guanmai_error(result: dict) -> str:
    """Convert a Guanmai API error response into a user-friendly message."""
    code = result.get("code")
    msg = result.get("msg", "")
    data = result.get("data")

    if code == 3401 or str(code) == "3401":
        sub_type = None
        if isinstance(data, dict):
            sub_type = data.get("type")
        reason = _ERROR_3401_SUBTYPES.get(int(sub_type or 0), msg)
        return f"观麦下单被拒: {reason}"

    if code == 3402 or str(code) == "3402":
        if isinstance(data, list):
            items = []
            for item in data[:5]:
                if isinstance(item, dict):
                    name = item.get("sku_name", item.get("sku_id", "?"))
                    stock = item.get("sale_stock_count", "?")
                    items.append(f"「{name}」(剩余 {stock})")
            if items:
                return f"库存不足: {', '.join(items)}"
        return f"库存不足: {msg}"

    return f"观麦下单失败 (code={code}): {msg}"


class TaskService:
    """Service class for order task operations scoped by merchant_id."""

    def __init__(self, db: AsyncSession, merchant_id: UUID) -> None:
        self.db = db
        self.merchant_id = merchant_id
        self._gm_client = None  # Lazily resolved per-merchant client

    async def _get_gm_client(self):
        """Get per-merchant GuanmaiClient, resolved lazily."""
        if self._gm_client is None:
            from app.services.guanmai_client import get_guanmai_client_for_merchant
            from app.models.merchant import Merchant
            result = await self.db.execute(
                select(Merchant).where(Merchant.id == self.merchant_id)
            )
            merchant = result.scalar_one_or_none()
            self._gm_client = get_guanmai_client_for_merchant(merchant)
        return self._gm_client

    async def _consume_quota_local(self, item_count: int) -> None:
        """Check and consume local quota atomically.

        Each product line costs 1 quota unit.
        Raises RuntimeError if insufficient quota.
        """
        from app.models.merchant import Merchant
        result = await self.db.execute(
            select(Merchant)
            .where(Merchant.id == self.merchant_id)
            .with_for_update()
        )
        merchant = result.scalar_one_or_none()
        if merchant is None:
            raise RuntimeError("商户不存在")

        remaining = merchant.total_quota - merchant.quota_used
        if remaining < item_count:
            raise RuntimeError(
                f"录单额度不足: 剩余 {remaining}, 本次需要 {item_count}。"
                f"请联系管理员增加额度。"
            )
        merchant.quota_used += item_count
        await self.db.flush()

    async def get_stats(self) -> dict[str, int]:
        result = await self.db.execute(
            select(OrderTask.status, func.count(OrderTask.id))
            .where(OrderTask.merchant_id == self.merchant_id)
            .group_by(OrderTask.status)
        )
        counts = {row[0].value: row[1] for row in result.all()}
        return {
            "pending": counts.get("pending", 0),
            "done": counts.get("done", 0),
            "failed": counts.get("failed", 0),
        }

    async def _get_reviewer_allowed_groups(self, user_id: UUID) -> list[str] | None:
        """Get list of group_ids this reviewer is allowed to see.

        Returns None if the user has access to ALL groups (no restrictions).
        Returns a list of wx_group_ids if restrictions apply.
        """
        from app.models.merchant import GroupBinding

        result = await self.db.execute(
            select(GroupBinding).where(GroupBinding.merchant_id == self.merchant_id)
        )
        bindings = list(result.scalars().all())

        if not bindings:
            return None  # No bindings configured → show all

        allowed_groups: list[str] = []
        has_any_restriction = False

        for binding in bindings:
            reviewer_ids = binding.reviewer_user_ids or []
            if not reviewer_ids:
                # No restriction on this group → everyone can see
                allowed_groups.append(binding.wx_group_id)
            else:
                has_any_restriction = True
                if str(user_id) in [str(rid) for rid in reviewer_ids]:
                    allowed_groups.append(binding.wx_group_id)

        if not has_any_restriction:
            return None  # No restrictions configured on any group

        return allowed_groups

    async def list_tasks(
        self,
        *,
        status: TaskStatus | None = None,
        created_after: datetime | None = None,
        created_before: datetime | None = None,
        receive_date: str | None = None,
        group_id: str | None = None,
        assignee_id: UUID | None = None,
        reviewer_uid: UUID | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[OrderTask], int]:
        query = select(OrderTask).where(OrderTask.merchant_id == self.merchant_id)
        count_query = select(func.count(OrderTask.id)).where(OrderTask.merchant_id == self.merchant_id)

        # Permission isolation: operator only sees their assigned groups
        if reviewer_uid is not None:
            allowed = await self._get_reviewer_allowed_groups(reviewer_uid)
            if allowed is not None:
                if not allowed: # If allowed is empty, no tasks are visible
                    return [], 0
                query = query.where(OrderTask.group_id.in_(allowed))
                count_query = count_query.where(OrderTask.group_id.in_(allowed))

        # Status filter
        if status is not None:
            query = query.where(OrderTask.status == status)
            count_query = count_query.where(OrderTask.status == status)

        # Assignee filter
        if assignee_id is not None:
            query = query.where(OrderTask.assignee_id == assignee_id)
            count_query = count_query.where(OrderTask.assignee_id == assignee_id)

        # Created date range filter
        if created_after is not None:
            query = query.where(OrderTask.created_at >= created_after)
            count_query = count_query.where(OrderTask.created_at >= created_after)
        if created_before is not None:
            query = query.where(OrderTask.created_at <= created_before)
            count_query = count_query.where(OrderTask.created_at <= created_before)

        # Receive date filter (from ai_result_json->>'receive_date')
        if receive_date is not None:
            query = query.where(
                OrderTask.ai_result_json["receive_date"].astext == receive_date
            )
            count_query = count_query.where(
                OrderTask.ai_result_json["receive_date"].astext == receive_date
            )

        # Group filter
        if group_id is not None:
            query = query.where(OrderTask.group_id == group_id)
            count_query = count_query.where(OrderTask.group_id == group_id)

        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        query = query.order_by(OrderTask.created_at.desc())
        query = query.offset((page - 1) * page_size).limit(page_size)
        result = await self.db.execute(query)
        tasks = list(result.scalars().all())

        return tasks, total

    async def get_task(self, task_id: UUID) -> OrderTask | None:
        result = await self.db.execute(
            select(OrderTask).where(
                OrderTask.id == task_id,
                OrderTask.merchant_id == self.merchant_id,
            )
        )
        return result.scalar_one_or_none()

    async def create_task(self, data: TaskCreate) -> OrderTask:
        task = OrderTask(
            source_event_id=data.source_event_id,
            merchant_id=self.merchant_id,
            group_id=data.group_id,
            user_id=data.user_id,
            message_type=data.message_type,
            raw_text=data.raw_text,
            raw_media_url=data.raw_media_url,
            ai_result_json=(data.ai_result.model_dump() if data.ai_result else None),
            status=TaskStatus.PENDING,
        )
        self.db.add(task)
        await self.db.flush()
        await self.db.refresh(task)
        return task

    async def update_task(self, task_id: UUID, data: TaskUpdate) -> OrderTask | None:
        task = await self.get_task(task_id)
        if task is None:
            return None

        if data.human_result is not None:
            task.human_result_json = data.human_result.model_dump()  # type: ignore[assignment]
        if data.status is not None:
            task.status = TaskStatus(data.status.value)

        await self.db.flush()
        await self.db.refresh(task)
        return task

    async def _submit_for_customer(
        self,
        *,
        customer_id: str,
        products: list[dict],
        target_date: str,
        receive_begin: str,
        receive_end: str,
        remark: str | None = None,
    ) -> tuple[str | None, bool]:
        """Create/append one Guanmai order for one customer."""
        client = await self._get_gm_client()
        active_orders = await client.list_active_orders(
            customer_id=customer_id,
            start_date=target_date,
            end_date=target_date,
        )

        actual_order_id: str | None = None
        is_append = False

        if active_orders:
            target_order = next(
                (o for o in active_orders if isinstance(o, dict) and o.get("id")),
                None,
            )
            if target_order is None:
                active_orders = []
            else:
                target_order_id = str(target_order.get("id"))
                actual_order_id = target_order_id
                is_append = True

                order_detail_resp = await client.get_order_detail(target_order_id)
                existing_skus = (order_detail_resp or {}).get("details", [])

                existing_sku_map: dict[str, float] = {}
                for detail in existing_skus:
                    if not isinstance(detail, dict):
                        continue
                    sku_id = str(detail.get("sku_id", ""))
                    qty = detail.get("quantity", detail.get("plan_weight", 0))
                    try:
                        existing_sku_map[sku_id] = float(qty)
                    except (ValueError, TypeError):
                        existing_sku_map[sku_id] = 0.0

                update_list: list[dict] = []
                create_list: list[dict] = []
                for p in products:
                    sku_id = str(p["sku_id"])
                    add_amount = float(p["count"])
                    spu_remark = p.get("spu_remark")
                    
                    item_def = {"sku_id": sku_id, "count": add_amount}
                    if spu_remark:
                        item_def["spu_remark"] = spu_remark
                        
                    if sku_id in existing_sku_map:
                        item_def["count"] = existing_sku_map[sku_id] + add_amount
                        update_list.append(item_def)
                    else:
                        create_list.append(item_def)

                if update_list:
                    await client.update_order_sku(target_order_id, update_list)
                if create_list:
                    await client.add_order_sku(target_order_id, create_list)

        if not active_orders:
            result = await client.create_order(
                customer_id=customer_id,
                products=products,
                receive_begin_time=receive_begin,
                receive_end_time=receive_end,
                remark=remark,
            )
            if not isinstance(result, dict):
                raise RuntimeError(f"create_order unexpected response: {result!r}")
            code = result.get("code")
            if code not in (0, "0", None):
                raise RuntimeError(_parse_guanmai_error(result))
            order_data = result.get("data") or {}
            actual_order_id = str(order_data.get("id") or order_data.get("order_id") or "") or None

        return actual_order_id, is_append

    async def confirm_task(self, task_id: UUID, data: TaskConfirm) -> OrderTask | None:
        task = await self.get_task(task_id)
        if task is None:
            return None

        task.human_result_json = data.human_result.model_dump()  # type: ignore[assignment]

        from app.models.merchant import GroupBinding
        from app.api.webhook import notify_wechat_group
        from app.services.guanmai_client import get_guanmai_client
        from app.services.order_validator import (
            ValidationResult,
            check_cutoff_time,
            check_stock,
            compute_default_receive_time,
        )

        binding_result = await self.db.execute(
            select(GroupBinding).where(
                and_(
                    GroupBinding.wx_group_id == task.group_id,
                    GroupBinding.merchant_id == self.merchant_id,
                )
            )
        )
        binding = binding_result.scalar_one_or_none()

        # Fallback date / time
        ai_date = None
        if task.ai_result_json and isinstance(task.ai_result_json, dict):
            ai_date = task.ai_result_json.get("receive_date")
        fallback_date = ai_date or (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")

        receive_begin = data.receive_begin_time
        receive_end = data.receive_end_time

        try:
            client = await self._get_gm_client()
            if not client.is_configured:
                task.status = TaskStatus.FAILED
                task.error_message = "观麦 API 未配置 (GM_APPID / GM_SECRET)"
                await self.db.flush()
                await self.db.refresh(task)
                return task

            # ── Pre-validation: cutoff time + default time ──
            pre_check = ValidationResult()
            pre_warnings: list[str] = []

            # Only fetch service_times if we need default receive times
            if not receive_begin or not receive_end:
                try:
                    service_times = await client.list_service_times()
                    active_st = service_times[0] if service_times else None

                    if active_st:
                        # 1) Cutoff time check
                        cutoff = check_cutoff_time(active_st)
                        pre_check.merge(cutoff)

                        # 2) Default receive time
                        default_begin, default_end = compute_default_receive_time(
                            active_st, target_date=fallback_date,
                        )
                        receive_begin = receive_begin or default_begin
                        receive_end = receive_end or default_end
                        logger.info(
                            "Using default receive time: %s ~ %s",
                            receive_begin, receive_end,
                        )
                except Exception as e:
                    logger.warning("Pre-validation failed (non-fatal): %s", e)

            # Block submission if cutoff time error
            if not pre_check.ok:
                task.status = TaskStatus.PENDING
                task.error_message = " | ".join(pre_check.errors)
                await self.db.flush()
                await self.db.refresh(task)
                return task

            date_groups = data.human_result.date_groups or []

            # ───── New date_groups path (multi-date / multi-store) ──────
            if date_groups:
                from app.services.fuzzy_store_match import fuzzy_match_store

                mapping = (binding.store_mappings if binding else None) or {}
                default_customer = binding.gm_customer_id if binding else None

                # Determine which groups to process
                if data.group_index is not None:
                    if data.group_index < 0 or data.group_index >= len(date_groups):
                        task.error_message = f"无效的组索引: {data.group_index}"
                        await self.db.flush()
                        await self.db.refresh(task)
                        return task
                    groups_to_submit = [(data.group_index, date_groups[data.group_index])]
                else:
                    groups_to_submit = list(enumerate(date_groups))

                # Preserve existing order_map
                order_map: dict[str, str] = {}
                if isinstance(task.openapi_order_id, dict):
                    order_map = dict(task.openapi_order_id)

                missing_stores: list[str] = []
                missing_skus_info: list[str] = []
                append_count = 0

                for idx, group in groups_to_submit:
                    group_date = group.receive_date or fallback_date
                    store_name = group.store_name.strip() if group.store_name else "默认"
                    group_key = f"{group_date}/{store_name}"

                    # Skip already-submitted groups
                    if group_key in order_map:
                        continue

                    # Resolve customer_id (fuzzy match)
                    if store_name == "默认" or not store_name:
                        customer_id = default_customer
                    else:
                        cid, matched_alias, _conf = fuzzy_match_store(store_name, mapping)
                        customer_id = cid or ""

                    if not customer_id:
                        missing_stores.append(store_name)
                        continue

                    # Build products
                    products: list[dict] = []
                    group_missing_skus: list[str] = []
                    for item in group.items:
                        if not item.sku_id:
                            group_missing_skus.append(item.sku_name or "未命名商品")
                        else:
                            p = {"sku_id": item.sku_id, "count": item.quantity}
                            if item.note:
                                p["spu_remark"] = item.note.strip()
                            products.append(p)

                    if group_missing_skus:
                        missing_skus_info.append(
                            f"[{group_key}] {', '.join(group_missing_skus)}"
                        )
                        continue

                    if not products:
                        continue

                    # Always use group_date for receive times (not fallback date)
                    group_begin = f"{group_date} 06:00:00"
                    group_end = f"{group_date} 22:00:00"

                    order_id, is_append = await self._submit_for_customer(
                        customer_id=customer_id,
                        products=products,
                        target_date=group_date,
                        receive_begin=group_begin,
                        receive_end=group_end,
                        remark=task.raw_text.strip() if task.raw_text else None,
                    )
                    if is_append:
                        append_count += 1
                    if order_id:
                        order_map[group_key] = order_id

                # Handle errors
                if missing_skus_info:
                    task.status = TaskStatus.PENDING
                    task.error_message = f"缺少商品映射: {'; '.join(missing_skus_info)}"
                    task.openapi_order_id = order_map or task.openapi_order_id
                    await self.db.flush()
                    await self.db.refresh(task)
                    return task

                if missing_stores:
                    task.status = TaskStatus.PENDING
                    task.error_message = (
                        f"以下门店未配置映射: {', '.join(missing_stores)}"
                    )
                    task.openapi_order_id = order_map or task.openapi_order_id
                    await self.db.flush()
                    await self.db.refresh(task)
                    return task

                task.openapi_order_id = order_map

                # Check if all groups submitted
                all_submitted = len(order_map) >= len(date_groups)
                if all_submitted:
                    task.status = TaskStatus.DONE
                    task.error_message = None
                else:
                    submitted_count = len(order_map)
                    task.status = TaskStatus.PENDING
                    task.error_message = f"已提交 {submitted_count}/{len(date_groups)} 组"

                # Append stock warnings if any
                if pre_warnings:
                    warning_text = "⚠ " + " | ".join(pre_warnings)
                    task.error_message = (
                        f"{task.error_message} — {warning_text}"
                        if task.error_message
                        else warning_text
                    )

                # Report quota consumption to Guanmai + local
                if order_map:
                    items_submitted = sum(
                        len(g.items)
                        for _idx, g in groups_to_submit
                        if f"{g.receive_date or fallback_date}/{(g.store_name or '默认').strip()}" in order_map
                    )
                    if items_submitted > 0:
                        # Local quota deduction
                        await self._consume_quota_local(items_submitted)
                        # Fire-and-forget quota report per customer
                        gm = await self._get_gm_client()
                        # Collect unique customer_ids that were actually submitted
                        for _idx, g in groups_to_submit:
                            gk = f"{g.receive_date or fallback_date}/{(g.store_name or '默认').strip()}"
                            if gk in order_map:
                                store_key = (g.store_name or "默认").strip().lower()
                                cid = normalized_map.get(store_key, default_customer or "")
                                if cid:
                                    asyncio.create_task(
                                        gm.consume_quota(
                                            customer_id=cid,
                                            order_count=1,
                                            order_line_count=len(g.items),
                                        )
                                    )

                # Notify
                submitted_in_this_call = [
                    (gk, order_map[gk])
                    for idx, g in groups_to_submit
                    for gk in [f"{g.receive_date or fallback_date}/{(g.store_name or '默认').strip()}"]
                    if gk in order_map
                ]
                if submitted_in_this_call:
                    lines = [f"订单已提交 {len(submitted_in_this_call)} 组:"]
                    for gk, oid in submitted_in_this_call:
                        lines.append(f"  {gk}: {oid}")
                    if append_count:
                        lines.append(f"其中 {append_count} 组为追单")
                    asyncio.create_task(
                        notify_wechat_group(
                            session=task.group_id,
                            content="\n".join(lines),
                            at=[task.user_id] if task.user_id and task.user_id != "unknown" else None,
                        )
                    )

            # ───── Legacy multi-store path (stores without date_groups) ──────
            elif data.human_result.stores:
                stores = data.human_result.stores
                from app.services.fuzzy_store_match import fuzzy_match_store

                mapping = (binding.store_mappings if binding else None) or {}

                missing_stores_legacy: list[str] = []
                store_payloads: list[tuple[str, str, list[dict]]] = []
                for store in stores:
                    store_name = store.store_name.strip()
                    cid, _matched, _conf = fuzzy_match_store(store_name, mapping)
                    customer_id = cid or ""
                    if not customer_id:
                        missing_stores_legacy.append(store_name)
                        continue

                    products_list: list[dict] = []
                    missing_skus_legacy: list[str] = []
                    for item in store.items:
                        if not item.sku_id:
                            missing_skus_legacy.append(item.sku_name or "未命名商品")
                        else:
                            products_list.append({"sku_id": item.sku_id, "count": item.quantity})

                    if missing_skus_legacy:
                        task.status = TaskStatus.PENDING
                        task.error_message = (
                            f"门店【{store_name}】缺少商品映射: {', '.join(missing_skus_legacy)}"
                        )
                        await self.db.flush()
                        await self.db.refresh(task)
                        return task

                    if products_list:
                        store_payloads.append((store_name, customer_id, products_list))

                if missing_stores_legacy:
                    task.status = TaskStatus.PENDING
                    task.error_message = (
                        f"以下门店未配置映射: {', '.join(missing_stores_legacy)}"
                    )
                    await self.db.flush()
                    await self.db.refresh(task)
                    return task

                target_date = fallback_date
                order_map_legacy: dict[str, str] = {}
                append_count_legacy = 0
                for store_name, customer_id, prods in store_payloads:
                    order_id, is_append = await self._submit_for_customer(
                        customer_id=customer_id,
                        products=prods,
                        target_date=target_date,
                        receive_begin=receive_begin or f"{target_date} 06:00:00",
                        receive_end=receive_end or f"{target_date} 22:00:00",
                    )
                    if is_append:
                        append_count_legacy += 1
                    if order_id:
                        order_map_legacy[store_name] = order_id

                task.openapi_order_id = order_map_legacy
                task.status = TaskStatus.DONE
                task.error_message = None

                # Report quota consumption to Guanmai + local
                total_items_legacy = sum(len(prods) for _, _, prods in store_payloads if _ in order_map_legacy)
                if total_items_legacy > 0:
                    await self._consume_quota_local(total_items_legacy)
                gm = await self._get_gm_client()
                for store_name, customer_id, prods in store_payloads:
                    if store_name in order_map_legacy:
                        asyncio.create_task(
                            gm.consume_quota(
                                customer_id=customer_id,
                                order_count=1,
                                order_line_count=len(prods),
                            )
                        )

                lines = [f"矩阵订单已提交：共 {len(order_map_legacy)} 个门店。"]
                for s, oid in order_map_legacy.items():
                    lines.append(f"{s}: {oid}")
                if append_count_legacy:
                    lines.append(f"其中 {append_count_legacy} 个门店为追单")
                asyncio.create_task(
                    notify_wechat_group(
                        session=task.group_id,
                        content="\n".join(lines),
                        at=[task.user_id] if task.user_id and task.user_id != "unknown" else None,
                    )
                )

            # ───── Single-store legacy path ──────
            else:
                customer_id = binding.gm_customer_id if binding else None
                if not customer_id:
                    task.status = TaskStatus.FAILED
                    task.error_message = "该群未绑定观麦客户ID，请先在设置页配置"
                    await self.db.flush()
                    await self.db.refresh(task)
                    return task

                products_single: list[dict] = []
                missing_skus_single: list[str] = []
                for item in data.human_result.items:
                    if not item.sku_id:
                        missing_skus_single.append(item.sku_name or "未命名商品")
                    else:
                        products_single.append({"sku_id": item.sku_id, "count": item.quantity})

                if missing_skus_single:
                    task.status = TaskStatus.PENDING
                    task.error_message = f"缺少商品映射: {', '.join(missing_skus_single)}"
                    await self.db.flush()
                    await self.db.refresh(task)
                    return task

                target_date = fallback_date
                actual_order_id, is_append = await self._submit_for_customer(
                    customer_id=customer_id,
                    products=products_single,
                    target_date=target_date,
                    receive_begin=receive_begin or f"{target_date} 06:00:00",
                    receive_end=receive_end or f"{target_date} 22:00:00",
                )

                task.openapi_order_id = {"default": actual_order_id} if actual_order_id else {}
                task.status = TaskStatus.DONE
                task.error_message = None

                # Report quota consumption to Guanmai + local
                if actual_order_id and customer_id:
                    await self._consume_quota_local(len(products_single))
                    gm = await self._get_gm_client()
                    asyncio.create_task(
                        gm.consume_quota(
                            customer_id=customer_id,
                            order_count=1,
                            order_line_count=len(products_single),
                        )
                    )

                item_count = len(data.human_result.items)
                if is_append:
                    reply_text = f"追单成功，已追加 {item_count} 个商品"
                else:
                    reply_text = f"订单已新建，共 {item_count} 个商品"
                if actual_order_id:
                    reply_text += f" (单号: {actual_order_id})"
                asyncio.create_task(
                    notify_wechat_group(
                        session=task.group_id,
                        content=reply_text,
                        at=[task.user_id] if task.user_id and task.user_id != "unknown" else None,
                    )
                )

        except Exception as e:
            logger.exception("Guanmai order creation failed for task %s", task_id)
            task.status = TaskStatus.FAILED
            task.error_message = f"观麦下单失败: {e!s}"

        await self.db.flush()
        await self.db.refresh(task)
        return task
