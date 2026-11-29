"""分层确认单 + 终孔申请 端到端场景测试。

用法（在 backend 目录下）：
    WORKBENCH_DB=/tmp/wb_scenario.sqlite3 .venv/bin/python tests/scenario_test.py

覆盖：项目归属隔离、层序/区间/末层越界核验、16/18 米双孔深版本回执、
两份确认单中 S6 的不同归层、终孔缺单提示、终孔回执可追溯、终孔后归层锁定。
"""
from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("WORKBENCH_DB", os.path.join(tempfile.mkdtemp(), "wb_scenario.sqlite3"))

from app.services import service_for  # noqa: E402
from app.services import layer_domain as domain  # noqa: E402
from app.store import store  # noqa: E402

lc = service_for("layer_confirmation")
fh = service_for("final_hole_application")
bh = service_for("borehole_record")

PASS = 0
FAIL = 0


def check(label: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  ✓ {label}")
    else:
        FAIL += 1
        print(f"  ✗ {label} {detail}")


def sample_map(confirmation: dict) -> dict[str, int | None]:
    return {item["样品编号"]: item["归层层序"] for item in confirmation["快照"]["土样归层"]}


print("场景 1：建东岸 ZK-12 的 16 米确认单草稿，只接纳东岸项目的地层和土样")
v1, missing = lc.create_entry(
    {"所属项目": "PROJ-EAST", "钻孔编号": "ZK-12", "引用孔深": "16 米", "签收人": "地质员"}
)
check("建单成功无缺失字段", missing == [] and v1 is not None, str(missing))
check("版本号为 1、孔深来源为申请指定", v1["版本号"] == 1 and v1["孔深来源"] == "申请指定")
check("引用孔深记录为 16", float(v1["引用孔深"]) == 16.0)
east_samples = sample_map(v1)
check("东岸确认单包含 S6", "S6" in east_samples)
check("东岸确认单包含 S3", "S3" in east_samples)
check("西岸同号样品 S6-W 不得出现", "S6-W" not in east_samples, str(east_samples))
check("草稿已标记越界错误（17 > 16）", any("越过" in e for e in v1["待解错误"]), str(v1["待解错误"]))
check("分界 7 米时 S6（8 米）归第 2 层", east_samples.get("S6") == 2, str(east_samples))

print("场景 2：西岸 ZK-12 建单，项目归属隔离，只能看到西岸土样")
w1, missing = lc.create_entry(
    {"所属项目": "PROJ-WEST", "钻孔编号": "ZK-12", "引用孔深": "10 米"}
)
check("西岸建单成功", w1 is not None and missing == [])
west_samples = sample_map(w1)
check("西岸确认单包含 S6-W", "S6-W" in west_samples)
check("西岸确认单不含东岸 S6", "S6" not in west_samples, str(west_samples))
check("西岸 9 米末层未越 10 米孔深", w1["待解错误"] == [], str(w1["待解错误"]))
entry, message = lc.run_action(w1["id"], "提交核验")
check("西岸确认单可正常签收", entry is not None and entry["status"] == "已签收", message)

print("场景 3：16 米下提交核验，必须指出第二层越界")
entry, message = lc.run_action(v1["id"], "提交核验")
check("越界时签收被拒绝", entry is None)
check("回执点明第二层越界", "第二层越界" in message and "17" in message and "16" in message, message)
v1 = lc.get_entry(v1["id"])
check("单据状态落为核验不通过", v1["status"] == "核验不通过", v1["status"])

print("场景 4：终孔申请并发提交 18 米，缺少已签收确认单时回执说明缺哪张单")
app1, missing = fh.create_entry(
    {"所属项目": "PROJ-EAST", "钻孔编号": "ZK-12", "申报孔深": "18 米"}
)
check("终孔申请已登记", app1 is not None and missing == [])
entry, message = fh.run_action(app1["id"], "提交终孔核对")
check("无签收单时终孔被拦截", entry is None)
check("回执列出缺失的确认单及现有单据", "缺少已签收的分层确认单" in message and v1["确认单编号"] in message, message)

print("场景 5：申请显式指定 16 米确认单，回执在 16 米孔深下指出第二层越界")
app2, _ = fh.create_entry(
    {
        "所属项目": "PROJ-EAST",
        "钻孔编号": "ZK-12",
        "申报孔深": "18 米",
        "指定确认单": v1["确认单编号"],
    }
)
entry, message = fh.run_action(app2["id"], "提交终孔核对")
check("指定 16 米单时终孔被拦截", entry is None)
check("回执写明按 16 米核验且第二层越界", "16" in message and "第二层越界" in message, message)
app2 = fh.get_entry(app2["id"])
check("回执留痕实际核验孔深 16 与确认单号", float(app2["核验孔深"]) == 16.0 and app2["核验确认单"] == v1["确认单编号"],
      str((app2["核验孔深"], app2["核验确认单"])))

print("场景 6：钻孔档案的确认终孔动作同样跨模块拦截并支持指定确认单")
east_borehole = next(r for r in store.rows("borehole_record")
                     if r["钻孔编号"] == "ZK-12" and r["所属项目"] == "PROJ-EAST")
entry, message = bh.run_action(east_borehole["id"], "确认终孔", {"指定确认单": v1["确认单编号"]})
check("档案终孔在 16 米越界时被拒绝", entry is None and "第二层越界" in message, message)

print("场景 7：第二份确认单把分界从 7 米改到 9 米，S6 改归第 1 层，两份单据并存")
v2, _ = lc.create_entry(
    {"所属项目": "PROJ-EAST", "钻孔编号": "ZK-12", "引用孔深": "16 米"}
)
entry, message = lc.run_action(
    v2["id"], "修改草稿", {"分界层序": "1", "新层底深度": "9 米", "备注说明": "分层分界 7→9"}
)
check("草稿修订成功", entry is not None, message)
v2 = lc.get_entry(v2["id"])
bottoms = [layer["层底深度"] for layer in v2["快照"]["分层版本"]]
check("分层分界已更新为 9、17", bottoms == [9.0, 17.0], str(bottoms))
check("9 米分界下 S6（8 米）归第 1 层", sample_map(v2).get("S6") == 1, str(sample_map(v2)))
v1 = lc.get_entry(v1["id"])
check("第一份确认单中 S6 仍归第 2 层", sample_map(v1).get("S6") == 2, str(sample_map(v1)))
check("16 米下 17 米末层仍然越界", any("越过" in e for e in v2["待解错误"]), str(v2["待解错误"]))

print("场景 8：16 米 V2 仍因第二层越界无法签收（改分界不改变末层越界）")
entry, message = lc.run_action(v2["id"], "提交核验")
check("V2 签收被拒绝", entry is None and "第二层越界" in message, message)

print("场景 9：18 米孔深版本确认单可签收（17 米末层不再越界），S6 在 7 米分界下归第 2 层")
v3, _ = lc.create_entry(
    {"所属项目": "PROJ-EAST", "钻孔编号": "ZK-12", "引用孔深": "18 米"}
)
entry, message = lc.run_action(v3["id"], "提交核验")
check("18 米版本签收成功", entry is not None and entry["status"] == "已签收", message)
v3 = lc.get_entry(v3["id"])
check("18 米单中 S6 按 7 米分界归第 2 层", sample_map(v3).get("S6") == 2, str(sample_map(v3)))
check("18 米单中 S3（5 米）归第 1 层", sample_map(v3).get("S3") == 1, str(sample_map(v3)))

print("场景 10：申报 16 米但最新签收单是 18 米版本，回执指出孔深版本不一致")
app3, _ = fh.create_entry(
    {"所属项目": "PROJ-EAST", "钻孔编号": "ZK-12", "申报孔深": "16 米"}
)
entry, message = fh.run_action(app3["id"], "提交终孔核对")
check("孔深版本不一致时终孔被拦截", entry is None)
check("回执同时写出 16 与 18 两个版本", "16" in message and "18" in message, message)
app3 = fh.get_entry(app3["id"])
check("回执记录实际核验所用 18 米孔深和确认单", float(app3["核验孔深"]) == 18.0 and app3["核验确认单"] == v3["确认单编号"],
      str((app3["核验孔深"], app3["核验确认单"])))

print("场景 11：西岸确认单不能用于东岸终孔（同号跨项目隔离）")
app5, _ = fh.create_entry(
    {
        "所属项目": "PROJ-EAST",
        "钻孔编号": "ZK-12",
        "申报孔深": "18 米",
        "指定确认单": w1["确认单编号"],
    }
)
entry, message = fh.run_action(app5["id"], "提交终孔核对")
check("跨项目指定确认单被拒绝", entry is None and "不属于" in message, message)

print("场景 12：按 18 米终孔通过，回执与钻孔档案都能查回实际孔深和确认单")
app4, _ = fh.create_entry(
    {"所属项目": "PROJ-EAST", "钻孔编号": "ZK-12", "申报孔深": "18 米"}
)
entry, message = fh.run_action(app4["id"], "提交终孔核对")
check("18 米终孔核验通过", entry is not None and entry["status"] == "已通过", message)
app4 = fh.get_entry(app4["id"])
check("终孔回执记录核验孔深 18", float(app4["核验孔深"]) == 18.0)
check("终孔回执记录确认单编号", app4["核验确认单"] == v3["确认单编号"], app4["核验确认单"])
east_borehole = next(r for r in store.rows("borehole_record")
                     if r["钻孔编号"] == "ZK-12" and r["所属项目"] == "PROJ-EAST")
check("钻孔档案状态置为已终孔", east_borehole["status"] == "已终孔", east_borehole["status"])
check("档案回写终孔孔深 18", float(east_borehole["终孔孔深"]) == 18.0, str(east_borehole.get("终孔孔深")))
check("档案回写终孔确认单", east_borehole["终孔确认单"] == v3["确认单编号"])
check("档案回写终孔申请编号", east_borehole["终孔申请"] == app4["申请编号"])
frozen = {item["样品编号"]: item["归层层序"] for item in east_borehole["冻结归层"]}
check("档案冻结归层含 S6→第2层", frozen.get("S6") == 2, str(frozen))
check("冻结归层不含西岸 S6-W", "S6-W" not in frozen, str(frozen))

print("场景 13：终孔后再次修改草稿，不得改变已签收土样的归层")
entry, message = lc.run_action(
    v1["id"], "修改草稿", {"分界层序": "1", "新层底深度": "9 米"}
)
check("改动 S6 归层（第2层→第1层）的草稿修订被拒绝", entry is None)
check("回执点名 S6 及其已签收归层", "S6" in message and "归层不得改变" in message, message)
v1 = lc.get_entry(v1["id"])
check("被拒后原草稿分界保持 7 米、S6 仍第 2 层",
      v1["快照"]["分层版本"][0]["层底深度"] == 7.0 and sample_map(v1).get("S6") == 2,
      str((v1["快照"]["分层版本"], sample_map(v1))))

print("场景 14：层序连续性与区间重叠的纯规则核验")
ok_rows = [{"层序编号": "1", "层底深度": "5"}, {"层序编号": "2", "层底深度": "9"}]
check("连续且递增的分层无错误", domain.validate_layers(ok_rows, 10.0) == [])
jump_rows = [{"层序编号": "1", "层底深度": "5"}, {"层序编号": "3", "层底深度": "9"}]
check("跳号被判为层序不连续", any("层序不连续" in e for e in domain.validate_layers(jump_rows, 10.0)))
overlap_rows = [{"层序编号": "1", "层底深度": "9"}, {"层序编号": "2", "层底深度": "9"}]
check("同值区间被判为重叠", any("重叠" in e for e in domain.validate_layers(overlap_rows, 10.0)))
reverse_rows = [{"层序编号": "1", "层底深度": "9"}, {"层序编号": "2", "层底深度": "7"}]
check("倒挂被判为重叠", any("重叠" in e for e in domain.validate_layers(reverse_rows, 10.0)))
beyond_rows = [{"层序编号": "1", "层底深度": "5"}, {"层序编号": "2", "层底深度": "11"}]
check("末层越界被判出", any("越过" in e for e in domain.validate_layers(beyond_rows, 10.0)))

print(f"\n结果：{PASS} 通过 / {FAIL} 失败")
raise SystemExit(1 if FAIL else 0)
