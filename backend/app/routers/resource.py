"""统一资源接口：查询、导出、登记和动作按模块 key 分派到领域服务。"""
from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.schemas import ActionPayload, ActionResult, EntryPayload, PageResult
from app.services import service_for

router = APIRouter(prefix="/api", tags=["业务资源"])


def require_service(module: str):
    service = service_for(module)
    if service is None:
        raise HTTPException(status_code=404, detail=f"未知业务模块：{module}")
    return service


def collect_filters(service, request: Request) -> dict[str, str]:
    return {
        key: value.strip()
        for key, value in request.query_params.items()
        if key in service.LIST_FIELDS and value.strip()
    }


def collect_range_filters(service, request: Request) -> dict[str, tuple[str | None, str | None]]:
    """解析区间参数：<字段>_start / <字段>_end（闭区间），仅放行服务声明的 RANGE_FIELDS。"""
    ranges: dict[str, tuple[str | None, str | None]] = {}
    params = request.query_params
    for field in getattr(service, "RANGE_FIELDS", ()):
        start_text = params.get(f"{field}_start", "").strip() or None
        end_text = params.get(f"{field}_end", "").strip() or None
        if start_text or end_text:
            ranges[field] = (start_text, end_text)
    return ranges


@router.get("/{module}", response_model=PageResult[dict])
def list_entries(
    module: str,
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=200),
) -> PageResult[dict]:
    service = require_service(module)
    filters = collect_filters(service, request)
    range_filters = collect_range_filters(service, request)
    items, total = service.list_entries(
        filters=filters, keyword=keyword, status=status, page=page, size=size,
        range_filters=range_filters)
    return PageResult(items=items, total=total, page=page, size=size)


@router.get("/{module}/export")
def export_entries(
    module: str,
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> StreamingResponse:
    service = require_service(module)
    filters = collect_filters(service, request)
    range_filters = collect_range_filters(service, request)
    items, _ = service.list_entries(
        filters=filters, keyword=keyword, status=status, page=1, size=1_000_000,
        range_filters=range_filters)
    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["id", *service.LIST_FIELDS, "status"])
    for item in items:
        values = [item.get("id"), *(item.get(field, "") for field in service.LIST_FIELDS),
                  item.get("status", "")]
        writer.writerow([
            "'" + str(value) if str(value or "").startswith(("=", "+", "-", "@")) else value
            for value in values
        ])
    return StreamingResponse(
        iter([output.getvalue()]), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{module}.csv"'},
    )


@router.get("/{module}/{entry_id}", response_model=dict)
def get_entry(module: str, entry_id: int) -> dict[str, Any]:
    service = require_service(module)
    entry = service.get_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"{service.ENTITY} {entry_id} 不存在或已归档")
    return entry


@router.post("/{module}", response_model=ActionResult)
def create_entry(module: str, payload: EntryPayload) -> ActionResult:
    service = require_service(module)
    entry, errors = service.create_entry(payload.values)
    if entry is None:
        # 区分“缺必填”与业务校验拒绝（如箱号串库、同一箱已发运），便于前端解释
        missing = [
            field for field in service.REQUIRED_FIELDS
            if not str(payload.values.get(field) or "").strip()
        ]
        if missing and all(err in missing for err in errors):
            return ActionResult(ok=False, message=f"缺少必填字段：{'、'.join(errors)}")
        return ActionResult(ok=False, message=f"登记被业务规则拒绝：{'；'.join(errors)}")
    return ActionResult(ok=True, message=f"{service.ENTITY}已登记", entry=entry)


@router.post("/{module}/{entry_id}/actions", response_model=ActionResult)
def run_action(module: str, entry_id: int, payload: ActionPayload) -> ActionResult:
    service = require_service(module)
    entry, message = service.run_action(entry_id, payload.action.strip())
    return ActionResult(ok=entry is not None, message=message, entry=entry)
