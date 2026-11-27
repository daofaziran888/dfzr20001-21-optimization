"""仓储养护与发运工作台的专项查询接口。

- GET /api/storage/shippable   按包装批翻仓日期范围筛选可备货箱记录
- GET /api/storage/check-box   发运工作台养护日期核对条（实时口径）
- GET /api/storage/evidence    重新入库检索：原版证据 + 当前待办 + 已办理发运快照
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from app.services import service_for

router = APIRouter(prefix="/api/storage", tags=["仓储养护专项"])


@router.get("/shippable")
def list_shippable(
    turning_start: str | None = Query(default=None, description="翻仓日期起（含），YYYY-MM-DD"),
    turning_end: str | None = Query(default=None, description="翻仓日期止（含），YYYY-MM-DD"),
) -> dict[str, Any]:
    """按翻仓日期范围（本箱所属包装批的生效翻仓日期）筛选可备货记录。"""
    storage_svc = service_for("storage")
    items = storage_svc.list_shippable_boxes(turning_start, turning_end)
    return {
        "items": items,
        "total": len(items),
        "口径": "本箱所属包装批最新已确认养护记录的翻仓日期",
        "筛选": {"翻仓日期_start": turning_start, "翻仓日期_end": turning_end},
    }


@router.get("/check-box")
def check_box(
    box_no: str = Query(..., description="箱号"),
    packing_id: int | None = Query(default=None),
    selected_date: str | None = Query(default=None, description="核对条上次选中的翻仓日期"),
) -> dict[str, Any]:
    """养护日期核对条：实时读当前日期口径，解释当前能否确认发运或是否需要重新筛选。"""
    storage_svc = service_for("storage")
    return storage_svc.check_box(box_no, packing_id=packing_id, selected_date=selected_date)


@router.get("/evidence")
def maintenance_evidence(
    box_no: str | None = Query(default=None, description="箱号"),
    packing_id: int | None = Query(default=None),
) -> dict[str, Any]:
    """原版养护凭据、当前待办以及已实际办理发运的当次快照。"""
    storage_svc = service_for("storage")
    return storage_svc.maintenance_evidence(box_no=box_no or "", packing_id=packing_id)
