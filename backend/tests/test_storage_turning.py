"""仓储养护翻仓口径与发运工作台全链路剧情测试（今天 = 2026-11-27）。

剧情：
1. 同一包装批(PACK-0003/BOX-A001)两次筛选：早班按未到期结果确认发运；
2. 收货组补报上一班实际翻仓日期有误（新养护待确认，不解除到期、不改口径）；
3. 补报养护确认后包装批已到期，重新筛选 + 新发运被拦截；
4. 已实际办理的发运仍保留当时快照，在途确认可核对当次真正办了什么；
5. 同一箱最多发运一次、串库拦截、日期变化触发重新筛选。
"""
from __future__ import annotations

import unittest

from app.services import service_for
from app.store import store


class StorageTurningCaliberTest(unittest.TestCase):

    def setUp(self):
        self.storage = service_for("storage")
        self.shipment = service_for("shipment")
        # 满足发运既有门禁（检测/认证/码段）
        for r in store.rows("testing"):
            r["status"] = "已确认"
        for r in store.rows("certification"):
            r["status"] = "已确认"
            r["有效期至"] = "2027-12-31"
        for r in store.rows("trace_code"):
            r["status"] = "已确认"
        # 重置剧情基线：补报记录回到待确认，清掉本测试创建的发运单
        for r in store.rows("storage"):
            if r.get("登记编号") == "STOR-A001-2":
                r["status"] = "待确认"
                r["pending"] = True
        ship_rows = store.rows("shipment")
        for r in list(ship_rows):
            if str(r.get("物流单号", "")).startswith("TRK-"):
                ship_rows.remove(r)

    def _create_shipment(self, box_no: str, tracking: str):
        return self.shipment.create_entry({
            "收货方": "剧情收货方",
            "物流单号": tracking,
            "发运日期": "2026-11-27",
            "承运单位": "剧情物流",
            "箱号": box_no,
        })

    def test_full_scenario(self):
        svc, ship = self.storage, self.shipment

        # ── 1. 第一次筛选：按当天翻仓日期范围，BOX-A001 未到期、可备货 ──
        first = svc.list_shippable_boxes("2026-12-01", "2026-12-31")
        a001 = next(x for x in first if x["箱号"] == "BOX-A001")
        self.assertTrue(a001["可备货"], a001["不可备货原因"])
        self.assertEqual(a001["包装批翻仓日期"], "2026-12-05")

        # 核对条：可确认，依据是最新已确认养护 STOR-A001-1
        check = svc.check_box("BOX-A001", selected_date="2026-12-05")
        self.assertTrue(check["可确认发运"], check["原因"])
        self.assertFalse(check["需重新筛选"])
        self.assertEqual(check["包装批翻仓日期"], "2026-12-05")

        # 早班装车员确认发运
        entry, errors = self._create_shipment("BOX-A001", "TRK-A001-MORNING")
        self.assertIsNotNone(entry, errors)
        entry["status"] = "待确认"
        done, msg = ship.run_action(int(entry["id"]), "确认发运")
        self.assertIsNotNone(done, msg)
        self.assertEqual(done["status"], "已确认")
        # 当次依据被固化为快照
        snapshot = done["养护快照"]
        self.assertEqual(snapshot["翻仓日期"], "2026-12-05")
        self.assertEqual(snapshot["箱号"], "BOX-A001")
        first_ship_id = int(done["id"])

        # ── 2. 同一箱再次发运：最多计一次，直接拦截 ──
        dup, dup_errors = self._create_shipment("BOX-A001", "TRK-A001-DUP")
        self.assertIsNone(dup)
        self.assertTrue(any("最多计一次" in e for e in dup_errors))

        # ── 3. 收货组补报（待确认）：口径不变，未确认养护不解除任何到期 ──
        report = next(r for r in store.rows("storage") if r.get("登记编号") == "STOR-A001-2")
        self.assertEqual(report["status"], "待确认")
        self.assertEqual(svc.effective_turning_date(3), "2026-12-05")
        # 待办里能看到这条待确认补报
        evidence = svc.maintenance_evidence(box_no="BOX-A001")
        self.assertTrue(any(t["类型"] == "养护待确认" for t in evidence["当前待办"]))

        # 核对条仍可确认其它箱，且证据中保留原版记录
        self.assertFalse(svc.is_packing_due(3))

        # ── 4. 补报养护确认：口径更新为 2026-11-20，包装批已到期 ──
        report["status"] = "待确认"
        confirmed, cmsg = svc.run_action(int(report["id"]), "记录养护")
        self.assertIsNotNone(confirmed, cmsg)
        self.assertEqual(confirmed["status"], "已确认")
        self.assertEqual(svc.effective_turning_date(3), "2026-11-20")
        self.assertTrue(svc.is_packing_due(3))

        # 重新按当天翻仓日期筛选：到期箱不再可备货
        second = svc.list_shippable_boxes("2026-11-01", "2026-12-31")
        a001_again = next(x for x in second if x["箱号"] == "BOX-A001")
        self.assertFalse(a001_again["可备货"])
        self.assertTrue(any("已到期" in r for r in a001_again["不可备货原因"]))
        # 同批的 BOX-A003 也随批口径变为到期（查询口径一致，不看各箱自带日期）
        a003 = next(x for x in second if x["箱号"] == "BOX-A003")
        self.assertEqual(a003["包装批翻仓日期"], "2026-11-20")
        self.assertFalse(a003["可备货"])

        # 尝试新发运被养护门禁拦截
        blocked, berrors = self._create_shipment("BOX-A003", "TRK-A003-AFTER")
        self.assertIsNotNone(blocked, berrors)  # 登记允许，确认时拦截
        blocked["status"] = "待确认"
        denied, dmsg = ship.run_action(int(blocked["id"]), "确认发运")
        self.assertIsNone(denied)
        self.assertIn("养护核对未通过", dmsg)
        self.assertIn("已到期", dmsg)
        # 被拦截的发运单没有写入养护快照
        self.assertNotIn("养护快照", blocked)

        # ── 5. 核对条：日期变化要能解释，并要求重新筛选 ──
        recheck = svc.check_box("BOX-A001", selected_date="2026-12-05")
        self.assertTrue(recheck["需重新筛选"])
        self.assertFalse(recheck["可确认发运"])
        self.assertIn("重新筛选", recheck["原因"])
        self.assertEqual(recheck["包装批翻仓日期"], "2026-11-20")

        # ── 6. 已实际办理的发运仍用当时翻仓与养护依据（快照不随后续变化改动）──
        shipped = store.find("shipment", first_ship_id)
        self.assertEqual(shipped["status"], "已确认")
        self.assertEqual(shipped["养护快照"]["翻仓日期"], "2026-12-05")

        # 在途确认：证据接口能看到原版凭据 + 当前待办 + 发运当次快照
        evidence2 = svc.maintenance_evidence(box_no="BOX-A001")
        self.assertEqual(evidence2["当前生效翻仓日期"], "2026-11-20")
        self.assertTrue(any(t["类型"] == "翻仓到期" for t in evidence2["当前待办"]))
        cred = next(c for c in evidence2["发运凭据"] if c["发运单ID"] == first_ship_id)
        self.assertEqual(cred["养护快照"]["翻仓日期"], "2026-12-05")
        # 原版养护记录全部保留（含已确认的两条）
        ids = {r["id"] for r in evidence2["原版养护记录"]}
        self.assertIn(int(report["id"]), ids)

    def test_conflict_box_is_blocked_and_isolated(self):
        svc = self.storage
        # 串库箱不可备货、不可发运
        mix = next(x for x in svc.list_shippable_boxes() if x["箱号"] == "BOX-MIX")
        self.assertFalse(mix["可备货"])
        self.assertTrue(any("串库" in r for r in mix["不可备货原因"]))
        _, errors = self.shipment.create_entry({
            "收货方": "x", "物流单号": "TRK-MIX", "发运日期": "2026-11-27",
            "承运单位": "y", "箱号": "BOX-MIX",
        })
        self.assertTrue(any("串库" in e for e in errors))

        # 串库记录不污染正常包装批口径（包装批3 仍由其正常记录决定）
        self.assertEqual(svc.effective_turning_date(3), "2026-12-05")

    def test_storage_list_range_uses_packing_caliber(self):
        # 列表的翻仓日期区间筛选也走包装批口径，而非记录自带日期
        items, total = self.storage.list_entries(
            range_filters={"翻仓日期": ("2026-12-01", "2026-12-31")})
        boxes = {r.get("箱号") for r in items}
        # BOX-A003 自带 2027-01-10，但按包装批口径 2026-12-05 命中区间
        self.assertIn("BOX-A003", boxes)
        # 每行都带统一口径派生字段
        for r in items:
            self.assertIn("包装批翻仓日期", r)
            self.assertIn("养护状态", r)


if __name__ == "__main__":
    unittest.main(verbosity=2)
