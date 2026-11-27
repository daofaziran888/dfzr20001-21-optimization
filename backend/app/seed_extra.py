"""仓储养护/发运口径的演示引导数据。

种子字典里只有泛化样例，这里在内存仓库初始化后补一套围绕「箱号 → 包装批 → 翻仓日期」
的真实数据（今天按 2026-11-27 看待），覆盖：
- 同一包装批多条养护记录：最新已确认才生效，未确认补报不解除到期、不改口径；
- 收货组补报纠正翻仓日期（同一包装批两次筛选、核对条日期变化需重新筛选）；
- 已实际办理发运的当次快照（之后日期再变也不动旧凭据）；
- 已到期、未到期、串库隔离、同箱已发运等可备货判定分支。
"""
from __future__ import annotations

from typing import Any

from app.store import Store

BOOTSTRAP_MARK = "_storage_bootstrap_done"


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def bootstrap_storage(store: Store) -> None:
    if getattr(store, BOOTSTRAP_MARK, False):
        return
    setattr(store, BOOTSTRAP_MARK, True)

    packing_rows = store.rows("packing")
    # 让包装批 2、3 处于已确认，作为箱号挂靠对象
    for row in packing_rows:
        if int(row.get("id", 0)) in (2, 3):
            row["status"] = "已确认"
            row["pending"] = False

    storage_rows = store.rows("storage")
    shipment_rows = store.rows("shipment")

    def add_storage(packing_id: int, box_no: str, turning_date: str, status: str,
                    code: str, *, note: str = "") -> dict[str, Any]:
        entry = {
            "id": _next_id(storage_rows),
            "status": status,
            "pending": status != "已确认",
            "abnormal": False,
            "frozen": False,
            "入库温度": "22",
            "入库湿度": "55",
            "陈化周期": "90天",
            "翻仓日期": turning_date,
            "登记编号": code,
            "负责人": "仓管员",
            "生效版本": "v1",
            "备注说明": note,
            "packing_id": packing_id,
            "packing_name": (store.find("packing", packing_id) or {}).get("登记编号", ""),
            "箱号": box_no,
        }
        storage_rows.append(entry)
        return entry

    # ── 包装批 PACK-0003：早班未到期确认发运 → 收货组补报（待确认）→ 确认后到期 ──
    # 较早的已确认记录自带日期与批口径不同，用来演示“查询口径统一按包装批生效日期”
    add_storage(3, "BOX-A003", "2027-01-10", "已确认", "STOR-A003-1",
                note="本箱自带翻仓日期较早登记，但批口径以最新已确认为准")
    add_storage(3, "BOX-A001", "2026-12-05", "已确认", "STOR-A001-1",
                note="早班核对依据：当时包装批生效翻仓日期未到期")
    add_storage(3, "BOX-A001", "2026-11-20", "待确认", "STOR-A001-2",
                note="收货组补报上一班实际记录：翻仓日期有误，正确日期已到期，尚未确认")

    # ── 包装批 PACK-0002：已到期；其中 BOX-A002 有一单已实际办理的发运（快照保留当时依据）──
    add_storage(2, "BOX-A004", "2026-11-10", "已确认", "STOR-A004-1",
                note="翻仓已到期，需先完成翻仓养护")
    add_storage(2, "BOX-A002", "2026-11-15", "已确认", "STOR-A002-1",
                note="当前包装批生效翻仓日期已到期，但发运单早已按当时依据办理")
    shipment_rows.append({
        "id": _next_id(shipment_rows),
        "status": "已确认",
        "pending": False,
        "abnormal": False,
        "frozen": False,
        "收货方": "城南茶行",
        "物流单号": "SHIP-A002-0001",
        "发运日期": "2026-11-20",
        "承运单位": "顺丰物流",
        "箱号": "BOX-A002",
        "packing_id": 2,
        "登记编号": "SHIP-A002-0001",
        "负责人": "早班装车员",
        "生效版本": "v1",
        "备注说明": "上一班已实际办理的发运，凭据按当时快照保留",
        "养护核对": "养护口径核对通过，可确认发运",
        "养护快照": {
            "箱号": "BOX-A002",
            "packing_id": 2,
            "包装批": "PACK-0002",
            "翻仓日期": "2026-12-15",
            "核对日期": "2026-11-20",
            "养护记录ID": None,
            "养护登记编号": "发运当时依据",
            "依据说明": "按本箱所属包装批最新已确认养护记录的翻仓日期核对",
        },
    })

    # ── 串库演示：BOX-MIX 同时挂在包装批 2 和 3，其记录被口径隔离 ──
    add_storage(2, "BOX-MIX", "2026-12-01", "已确认", "STOR-MIX-1", note="串库记录一")
    add_storage(3, "BOX-MIX", "2026-12-02", "已确认", "STOR-MIX-2", note="串库记录二")

    store.log_event("storage", 0, "bootstrap",
                    {"boxes": ["BOX-A001", "BOX-A002", "BOX-A003", "BOX-A004", "BOX-MIX"]})
