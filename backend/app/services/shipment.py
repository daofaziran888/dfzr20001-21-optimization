"""发运交接领域服务：确认发运信息，校验收货方与物流信息完整性，关联溯源码段。

养护发运规则：
1. 确认发运前必须通过仓储养护的翻仓日期门禁（口径见 StorageService.gate_for_shipment）。
2. 门禁通过时把当次翻仓/养护依据固化为「养护快照」写入发运单；之后养护日期再变化，
   已实际办理的发运仍以快照为准，在途确认可核对当次真正办了什么。
3. 同一箱号最多计入一次已确认发运，箱号串库同样拦截。
"""
from __future__ import annotations

from typing import Any
from app.services.base import BaseModuleService
from app.store import store

class ShipmentService(BaseModuleService):
    MODULE = "shipment"
    ENTITY = "发运单"
    OPERATION_TERM = "确认发运"
    LIST_FIELDS = ["收货方", "物流单号", "发运日期", "承运单位", "箱号", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["收货方", "物流单号", "发运日期", "承运单位"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认发运": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []

    def validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors = []
        tracking_no = str(values.get("物流单号", "")).strip()
        if tracking_no:
            existing = [r for r in store.rows(self.MODULE)
                        if r.get("物流单号") == tracking_no and r.get("status") == "已确认"]
            if existing:
                errors.append(f"物流单号 {tracking_no} 已有已确认发运记录")

        box_no = str(values.get("箱号", "") or "").strip()
        if box_no:
            storage_svc = self._storage_service()
            if storage_svc is not None:
                owner_id, conflict = storage_svc.resolve_packing_for_box(box_no)
                if conflict:
                    errors.append(f"箱号 {box_no} 存在串库记录（关联了多个包装批），请先理库再发运")
                packing_id = values.get("packing_id")
                if packing_id is not None and owner_id is not None and owner_id != int(packing_id):
                    errors.append(
                        f"箱号 {box_no} 归属包装批 {owner_id}，与所选包装批 {int(packing_id)} 不一致"
                    )
                # 同一箱最多发运一次
                if self.find_confirmed_by_box(box_no) is not None:
                    errors.append(f"箱号 {box_no} 已有已确认发运记录，同一箱最多计一次")
        return errors

    def on_confirm(self, entry: dict[str, Any], action: str) -> tuple[bool, str | None]:
        """发运确认前必须经过门禁。"""
        if action == "确认发运":
            # 养护翻仓门禁：按本箱所属包装批当前生效的翻仓日期核对，并固化当次依据
            box_no = str(entry.get("箱号", "") or "").strip()
            storage_svc = self._storage_service()
            if box_no and storage_svc is not None:
                ok, reason, snapshot = storage_svc.gate_for_shipment(box_no)
                if not ok:
                    return False, f"养护核对未通过：{reason}"
                entry["养护核对"] = reason
                entry["养护快照"] = snapshot

            batch_no = entry.get("批次号", "")
            if batch_no:
                # 检测报告门禁
                all_testing = [r for r in store.rows("testing") if r.get("status") == "已确认"]
                if not all_testing:
                    return False, "缺少已签收的检测报告，不允许确认发运"

                # 认证资质门禁（有效期检查）
                from datetime import datetime
                all_cert = [r for r in store.rows("certification") if r.get("status") == "已确认"]
                valid_cert = False
                for c in all_cert:
                    try:
                        expiry = str(c.get("有效期至", ""))[:10]
                        if datetime.strptime(expiry, "%Y-%m-%d") >= datetime.now():
                            valid_cert = True
                            break
                    except ValueError:
                        continue
                if not valid_cert:
                    return False, "缺少有效期内的认证资质证书，不允许确认发运"

                # 溯源码段已激活
                trace_codes = [r for r in store.rows("trace_code") if r.get("status") == "已确认"]
                if not trace_codes:
                    return False, "缺少已激活的溯源码段，不允许确认发运"

                # 包装已确认
                lineage = store.get_batch_lineage_nodes(batch_no)
                for n in lineage:
                    if n["module"] == "packing":
                        pack_entry = store.find("packing", n["entry_id"])
                        if pack_entry and pack_entry.get("status") != "已确认":
                            return False, "该批次的包装规格尚未确认，请先确认包装后再发运"

                # 冻结检查
                for n in lineage:
                    if store.is_frozen(n["module"], n["entry_id"]):
                        reason = store.get_frozen_reason(n["module"], n["entry_id"])
                        return False, f"批次中存在冻结记录（{reason}），不允许发运"
        return True, None

    def list_entries(self, *, filters=None, keyword=None, status=None, page=1, size=20,
                     range_filters=None):
        items, total = super().list_entries(
            filters=filters, keyword=keyword, status=status, page=page, size=size,
            range_filters=range_filters)
        decorated = []
        for row in items:
            item = dict(row)
            if row.get("status") == "已确认":
                item.setdefault("养护核对", row.get("养护核对", "已按发运时养护快照办理"))
            else:
                item["养护核对"] = row.get("养护核对", "待核对")
            decorated.append(item)
        return decorated, total

    def find_confirmed_by_box(self, box_no: str) -> dict[str, Any] | None:
        """该箱号是否已有已确认发运（同一箱最多计一次）。"""
        box_no = str(box_no or "").strip()
        if not box_no:
            return None
        for row in store.rows(self.MODULE):
            if str(row.get("箱号", "") or "").strip() == box_no and row.get("status") == "已确认":
                return row
        return None

    def list_shipments_for_box(self, box_no: str) -> list[dict[str, Any]]:
        """箱号关联的全部发运单（含各状态），用于在途/凭据核对。"""
        box_no = str(box_no or "").strip()
        if not box_no:
            return []
        return [
            dict(row) for row in store.rows(self.MODULE)
            if str(row.get("箱号", "") or "").strip() == box_no
        ]

    def get_shipped_batches(self) -> list[dict[str, Any]]:
        """获取已发运的批次清单。"""
        return [r for r in store.rows(self.MODULE) if r.get("status") == "已确认"]

    def get_trace_codes_for_shipment(self, shipment_entry_id: int) -> list[dict[str, Any]]:
        """获取关联到发运单的溯源码段。"""
        return [r for r in store.rows("trace_code") if r.get("shipment_id") == shipment_entry_id]

    def get_shipment_lineage(self, shipment_entry_id: int) -> list[dict[str, Any]]:
        """获取发运单关联的完整批次追溯链。"""
        entry = store.find(self.MODULE, shipment_entry_id)
        if entry is None:
            return []
        batch_no = entry.get("批次号", "")
        if not batch_no:
            return []
        lineage = store.get_lineage(batch_no)
        result = []
        for node in lineage:
            row = store.find(node["module"], node["entry_id"])
            if row:
                result.append({
                    "module": node["module"],
                    "entry_id": node["entry_id"],
                    "status": row.get("status", ""),
                    "data": dict(row),
                })
        return result

    def _storage_service(self):
        from app.services.storage import StorageService
        from app.services import SERVICES
        svc = SERVICES.get("storage")
        return svc if isinstance(svc, StorageService) else None
