"""仓储养护领域服务：监控入库环境参数，跟踪陈化周期与翻仓计划，关联包装批次。

统一口径（查询、筛选、发运资格共用同一套规则）：
1. 箱号绑定唯一包装批：同箱号在养护记录中指向不同包装批视为「串库」，业务一律拒绝。
2. 包装批的生效翻仓日期 = 该包装批下【最新一条已确认】养护记录的翻仓日期；
   草稿/待确认/已撤回的新养护不参与口径，也不会解除已到期待办。
3. 到期判定：生效翻仓日期早于今天即为已到期（待办），今天及以后为未到期（可备货）。
4. 发运确认时按上述口径做养护门禁，并把当次依据固化为快照；已办理的发运永远以快照为准。
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.services.base import BaseModuleService, parse_date
from app.store import store


class StorageService(BaseModuleService):
    MODULE = "storage"
    ENTITY = "养护记录"
    OPERATION_TERM = "记录养护"
    LIST_FIELDS = ["箱号", "入库温度", "入库湿度", "陈化周期", "翻仓日期", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["入库温度", "入库湿度"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"记录养护": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []
    RANGE_FIELDS = ("翻仓日期",)

    CONFIRMED = "已确认"

    def validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors = []
        temp = store.parse_weight(values.get("入库温度", "0"))
        if temp < -5:
            errors.append("入库温度不宜低于-5℃")
        elif temp > 35:
            errors.append("入库温度不宜高于35℃（需冷藏保管的茶类请使用冷库）")
        humidity = store.parse_weight(values.get("入库湿度", "0"))
        if humidity <= 0 or humidity > 100:
            errors.append("入库湿度应在1-100%之间")

        box_no = str(values.get("箱号", "") or "").strip()
        packing_id = values.get("packing_id")
        if packing_id is not None:
            packing = store.find("packing", int(packing_id))
            if packing is None:
                errors.append(f"包装批 {packing_id} 不存在")
            elif packing.get("status") != "已确认":
                errors.append(f"包装批 {packing_id} 未确认")
        # 箱号相同不能串库：同箱号已挂在别的包装批下时拒绝登记
        if box_no:
            owner_id, conflict = self.resolve_packing_for_box(box_no)
            if conflict and packing_id is not None and owner_id != int(packing_id):
                errors.append(
                    f"箱号 {box_no} 已归属包装批 {owner_id}，不能串库到包装批 {int(packing_id)}"
                )
        return errors

    def on_confirm(self, entry: dict[str, Any], action: str) -> tuple[bool, str | None]:
        if action == "记录养护":
            batch_no = entry.get("批次号", "")
            if batch_no:
                packing_id = entry.get("packing_id")
                if packing_id is not None:
                    packing = store.find("packing", int(packing_id))
                    if packing:
                        entry["packing_name"] = packing.get("登记编号", str(packing_id))
        return True, None

    # ── 统一口径：箱号 → 包装批 → 生效翻仓日期 ──

    def resolve_packing_for_box(self, box_no: str) -> tuple[int | None, bool]:
        """按箱号反查所属包装批。

        返回 (packing_id, 是否串库)。同一箱号指向多个包装批时返回最先登记的那个并标记冲突。
        养护记录无论是否已确认都代表实物库位，因此串库检测看全部记录。
        """
        box_no = str(box_no or "").strip()
        if not box_no:
            return None, False
        owner_ids: list[int] = []
        for row in store.rows(self.MODULE):
            if str(row.get("箱号", "") or "").strip() != box_no:
                continue
            pid = row.get("packing_id")
            if pid is None:
                continue
            pid = int(pid)
            if pid not in owner_ids:
                owner_ids.append(pid)
        if not owner_ids:
            return None, False
        return owner_ids[0], len(owner_ids) > 1

    def latest_confirmed_storage(self, packing_id: int) -> dict[str, Any] | None:
        """包装批下最新一条已确认养护记录——唯一参与翻仓口径的记录。

        串库箱（同箱号挂到多个包装批）的记录属于异常库位，不参与任何正常包装批的口径，
        避免一条串库记录把整批的生效翻仓日期带偏。
        """
        candidates = []
        for row in store.rows(self.MODULE):
            if row.get("packing_id") != packing_id or row.get("status") != self.CONFIRMED:
                continue
            box_no = str(row.get("箱号", "") or "").strip()
            if box_no:
                owner_id, conflict = self.resolve_packing_for_box(box_no)
                if conflict or owner_id != packing_id:
                    continue  # 串库箱记录隔离，不作为本批口径依据
            candidates.append(row)
        if not candidates:
            return None
        return max(candidates, key=lambda r: int(r.get("id", 0)))

    def effective_turning_date(self, packing_id: int | None) -> str | None:
        """包装批当前生效的翻仓日期（仅已确认养护记录算数）。"""
        if packing_id is None:
            return None
        latest = self.latest_confirmed_storage(int(packing_id))
        if latest is None:
            return None
        return str(latest.get("翻仓日期", "") or "")[:10] or None

    def effective_packing_for_row(self, row: dict[str, Any]) -> int | None:
        """一条养护记录所属的包装批：优先显式关联，其次按箱号反查。"""
        if row.get("packing_id") is not None:
            return int(row["packing_id"])
        pid, _ = self.resolve_packing_for_box(str(row.get("箱号", "") or ""))
        return pid

    def range_value(self, row: dict[str, Any], field: str) -> Any:
        """区间筛选口径：翻仓日期一律按本箱所属包装批的生效翻仓日期，而不是记录自身随手填的值。"""
        if field == "翻仓日期":
            return self.effective_turning_date(self.effective_packing_for_row(row))
        return row.get(field)

    def is_overdue_turning(self, entry: dict[str, Any]) -> bool:
        """判断记录对应包装批是否已超过翻仓期限（沿用统一口径）。"""
        packing_id = self.effective_packing_for_row(entry)
        return self.is_packing_due(packing_id)

    def is_packing_due(self, packing_id: int | None, today: date | None = None) -> bool:
        """包装批翻仓是否已到期：无已确认养护依据时不算到期（按无依据单独提示）。"""
        effective = parse_date(self.effective_turning_date(packing_id))
        if effective is None:
            return False
        return effective < (today or date.today())

    # ── 列表与装饰 ──

    def decorate(self, row: dict[str, Any], today: date | None = None) -> dict[str, Any]:
        """给养护记录补充统一口径下的派生字段（返回副本，不改库存原行）。"""
        today = today or date.today()
        item = dict(row)
        packing_id = self.effective_packing_for_row(row)
        packing_name = ""
        if packing_id is not None:
            packing = store.find("packing", packing_id)
            packing_name = str(packing.get("登记编号", "")) if packing else ""
        effective_date = self.effective_turning_date(packing_id)
        item["packing_id"] = packing_id
        item["包装批"] = packing_name or (str(packing_id) if packing_id is not None else "")
        item["包装批翻仓日期"] = effective_date or ""
        if effective_date is None:
            item["养护状态"] = "无已确认养护依据"
        elif parse_date(effective_date) < today:
            item["养护状态"] = "已到期"
        else:
            item["养护状态"] = "未到期"
        return item

    def list_entries(self, *, filters=None, keyword=None, status=None, page=1, size=20,
                     range_filters=None):
        items, total = super().list_entries(
            filters=filters, keyword=keyword, status=status, page=page, size=size,
            range_filters=range_filters)
        return [self.decorate(row) for row in items], total

    # ── 可备货筛选 ──

    def list_shippable_boxes(
        self,
        start_text: str | None = None,
        end_text: str | None = None,
        today: date | None = None,
    ) -> list[dict[str, Any]]:
        """按包装批生效翻仓日期范围筛选可备货箱记录。

        每个箱号只归并出一条（发运最多计同一箱一次），返回项带「可备货」标记与不可备货原因，
        便于工作台解释「为什么仍可确认 / 为什么要重新筛选」。
        """
        today = today or date.today()
        start = parse_date(start_text)
        end = parse_date(end_text)
        shipment_svc = self._shipment_service()

        seen_boxes: set[str] = set()
        result: list[dict[str, Any]] = []
        for row in store.rows(self.MODULE):
            box_no = str(row.get("箱号", "") or "").strip()
            if not box_no or box_no in seen_boxes:
                continue
            seen_boxes.add(box_no)
            packing_id, conflict = self.resolve_packing_for_box(box_no)
            effective_text = self.effective_turning_date(packing_id)
            effective = parse_date(effective_text)
            if effective is None:
                continue  # 无已确认养护依据，不进入可备货筛选结果
            if start and effective < start:
                continue
            if end and effective > end:
                continue

            reasons: list[str] = []
            if conflict:
                reasons.append("箱号串库：同箱号关联了多个包装批")
            if effective < today:
                reasons.append(f"包装批翻仓日期 {effective_text} 已到期，需先完成翻仓养护")
            shipped = shipment_svc.find_confirmed_by_box(box_no) if shipment_svc else None
            if shipped is not None:
                ship_label = shipped.get("登记编号") or shipped.get("id")
                reasons.append(
                    f"该箱已计入发运单 {ship_label}，同一箱最多发运一次"
                )
            latest = self.latest_confirmed_storage(packing_id) if packing_id is not None else None
            result.append({
                "箱号": box_no,
                "packing_id": packing_id,
                "包装批": (store.find("packing", packing_id) or {}).get("登记编号", "")
                          if packing_id is not None else "",
                "包装批翻仓日期": effective_text,
                "养护到期": effective < today,
                "可备货": not reasons,
                "不可备货原因": reasons,
                "依据养护记录ID": latest.get("id") if latest else None,
                "已发运单ID": shipped.get("id") if shipped else None,
            })
        result.sort(key=lambda item: (item["包装批翻仓日期"], item["箱号"]))
        return result

    # ── 发运工作台核对条 ──

    def check_box(
        self,
        box_no: str,
        packing_id: int | None = None,
        selected_date: str | None = None,
        today: date | None = None,
    ) -> dict[str, Any]:
        """养护日期核对条：实时读当前数据，决定这箱现在能否确认发运。

        selected_date 是核对条上次筛选时选中的翻仓日期；若与当前生效日期不一致，
        显式提示需要重新筛选，并解释变化原因。
        """
        today = today or date.today()
        box_no = str(box_no or "").strip()
        owner_id, conflict = self.resolve_packing_for_box(box_no)
        if packing_id is not None:
            packing_id = int(packing_id)
        elif owner_id is not None:
            packing_id = owner_id

        packing_name = ""
        if packing_id is not None:
            packing = store.find("packing", packing_id)
            packing_name = str(packing.get("登记编号", "")) if packing else ""

        effective_text = self.effective_turning_date(packing_id)
        effective = parse_date(effective_text)
        evidence = self.evidence_records(packing_id, box_no)

        reasons: list[str] = []
        if not box_no:
            reasons.append("未提供箱号，无法核对养护口径")
        if conflict:
            reasons.append("箱号串库：同一箱号关联了多个包装批，请先理库")
        if packing_id is None:
            reasons.append("查不到该箱所属包装批")
        if effective is None:
            reasons.append("该包装批没有已确认的养护记录，未确认的新养护不能作为发运依据")
        elif effective < today:
            reasons.append(f"包装批生效翻仓日期 {effective_text} 已到期，请先翻仓并确认养护后再发运")

        shipment_svc = self._shipment_service()
        shipped = shipment_svc.find_confirmed_by_box(box_no) if shipment_svc and box_no else None
        if shipped is not None:
            ship_label = shipped.get("登记编号") or shipped.get("id")
            reasons.append(
                f"该箱已由发运单 {ship_label} 发运，同一箱最多计一次"
            )

        selected = parse_date(selected_date)
        date_changed = selected is not None and effective != selected
        if date_changed:
            reasons.append(
                f"核对条选中的翻仓日期 {str(selected)} 与当前生效日期 {effective_text or '无'} 不一致，"
                "收货组补报后口径已更新，请重新筛选"
            )

        can_confirm = not reasons
        return {
            "箱号": box_no,
            "packing_id": packing_id,
            "包装批": packing_name,
            "今日": today.isoformat(),
            "包装批翻仓日期": effective_text or "",
            "养护到期": (effective < today) if effective else False,
            "串库": conflict,
            "可确认发运": can_confirm,
            "需重新筛选": date_changed,
            "原因": "；".join(reasons) if reasons else "养护口径核对通过，可确认发运",
            "已发运单ID": shipped.get("id") if shipped else None,
            "依据记录": evidence,
            "当前待办": self.pending_todos(packing_id, box_no, today=today),
        }

    def evidence_records(self, packing_id: int | None, box_no: str = "") -> list[dict[str, Any]]:
        """原版证据：该包装批/箱号下的全部养护记录（含草稿、待确认），保留原始状态与日期。"""
        rows = []
        for row in store.rows(self.MODULE):
            same_packing = packing_id is not None and row.get("packing_id") == packing_id
            same_box = bool(str(box_no or "").strip()) and str(row.get("箱号", "") or "").strip() == str(box_no).strip()
            if same_packing or same_box:
                rows.append({
                    "id": row.get("id"),
                    "登记编号": row.get("登记编号", ""),
                    "箱号": row.get("箱号", ""),
                    "packing_id": row.get("packing_id"),
                    "翻仓日期": str(row.get("翻仓日期", "") or "")[:10],
                    "status": row.get("status", ""),
                    "pending": row.get("pending", False),
                })
        rows.sort(key=lambda item: int(item.get("id", 0)))
        return rows

    def pending_todos(self, packing_id: int | None, box_no: str = "",
                      today: date | None = None) -> list[dict[str, Any]]:
        """目前待做事项：已到期未翻仓 + 尚未确认的新养护记录（它们不解决到期）。"""
        today = today or date.today()
        todos: list[dict[str, Any]] = []
        effective_text = self.effective_turning_date(packing_id)
        effective = parse_date(effective_text)
        if effective is not None and effective < today:
            todos.append({
                "类型": "翻仓到期",
                "说明": f"包装批生效翻仓日期 {effective_text} 已到期，需完成翻仓并登记确认养护",
            })
        for row in self.evidence_records(packing_id, box_no):
            if row["status"] != self.CONFIRMED:
                todos.append({
                    "类型": "养护待确认",
                    "说明": f"养护记录 {row['登记编号'] or row['id']} 状态为{row['status']}，"
                            "未确认前不改变翻仓口径",
                    "养护记录ID": row["id"],
                })
        return todos

    def maintenance_evidence(self, box_no: str = "", packing_id: int | None = None,
                             today: date | None = None) -> dict[str, Any]:
        """重新进入仓库检索时的证据包：原版凭据 + 当前待办 + 已办理发运的当次快照。"""
        today = today or date.today()
        box_no = str(box_no or "").strip()
        owner_id, conflict = self.resolve_packing_for_box(box_no) if box_no else (None, False)
        if packing_id is not None:
            packing_id = int(packing_id)
        elif owner_id is not None:
            packing_id = owner_id

        shipment_svc = self._shipment_service()
        shipments = shipment_svc.list_shipments_for_box(box_no) if shipment_svc and box_no else []
        effective_text = self.effective_turning_date(packing_id)
        return {
            "箱号": box_no,
            "packing_id": packing_id,
            "串库": conflict,
            "当前生效翻仓日期": effective_text or "",
            "今日": today.isoformat(),
            "原版养护记录": self.evidence_records(packing_id, box_no),
            "当前待办": self.pending_todos(packing_id, box_no, today=today),
            "发运凭据": [
                {
                    "发运单ID": item.get("id"),
                    "登记编号": item.get("登记编号", ""),
                    "status": item.get("status", ""),
                    "养护核对": item.get("养护核对", ""),
                    "养护快照": item.get("养护快照"),
                }
                for item in shipments
            ],
        }

    # ── 发运门禁（供 ShipmentService 调用）──

    def gate_for_shipment(self, box_no: str, today: date | None = None) -> tuple[bool, str, dict[str, Any]]:
        """发运确认前的养护门禁，返回 (是否通过, 说明, 当次依据快照)。"""
        check = self.check_box(box_no, today=today)
        if not check["可确认发运"]:
            return False, check["原因"], {}
        packing_id = check["packing_id"]
        latest = self.latest_confirmed_storage(packing_id) if packing_id is not None else None
        snapshot = {
            "箱号": box_no,
            "packing_id": packing_id,
            "包装批": check["包装批"],
            "翻仓日期": check["包装批翻仓日期"],
            "核对日期": check["今日"],
            "养护记录ID": latest.get("id") if latest else None,
            "养护登记编号": latest.get("登记编号", "") if latest else "",
            "依据说明": "按本箱所属包装批最新已确认养护记录的翻仓日期核对",
        }
        return True, check["原因"], snapshot

    def _shipment_service(self):
        # 延迟导入避免服务注册阶段的循环依赖
        from app.services.shipment import ShipmentService
        from app.services import SERVICES
        svc = SERVICES.get("shipment")
        return svc if isinstance(svc, ShipmentService) else None

    # ── 兼容旧接口 ──

    def get_storage_status(self, batch_no: str) -> dict[str, Any] | None:
        """获取指定批次的最新仓储养护状态。"""
        rows = store.rows(self.MODULE)
        batch_rows = [r for r in rows if r.get("批次号") == batch_no]
        return batch_rows[-1] if batch_rows else None

    def get_storage_by_packing(self, packing_id: int) -> list[dict[str, Any]]:
        """获取关联到指定包装批的仓储养护记录。"""
        rows = store.rows(self.MODULE)
        return [r for r in rows if r.get("packing_id") == packing_id]
