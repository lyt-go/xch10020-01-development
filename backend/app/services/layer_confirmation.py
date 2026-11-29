"""分层确认单领域服务：按孔核验地层区间与土样归层，签收后形成不可变快照。"""
from __future__ import annotations

from typing import Any

from app.services import layer_domain as domain
from app.services.base import BaseModuleService
from app.store import store


class LayerConfirmationService(BaseModuleService):
    MODULE = "layer_confirmation"
    ENTITY = "分层确认单"
    LIST_FIELDS = [
        "确认单编号", "所属项目", "钻孔编号", "版本号", "引用孔深",
        "孔深来源", "核验结论", "签收人", "签收时间", "备注说明",
    ]
    REQUIRED_FIELDS = ["所属项目", "钻孔编号"]
    STATUS_ORDER = ["草稿", "核验不通过", "已签收", "已作废"]
    ACTION_RULES = {
        "提交核验": "已签收",
        "修改草稿": "草稿",
        "作废确认单": "已作废",
    }
    NEGATIVE_ACTIONS = ["作废确认单"]

    # 带表单的动作，前端据此弹出字段录入框。
    FORM_ACTIONS: dict[str, list[str]] = {
        "修改草稿": ["分界层序", "新层底深度", "备注说明"],
    }

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        with store.edit(self.MODULE):
            return self._create_entry(values)

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing

        project = str(values["所属项目"]).strip()
        borehole_no = str(values["钻孔编号"]).strip()
        borehole = domain.find_borehole(project, borehole_no)
        rows = store.rows(self.MODULE)

        # 申请里可显式指定孔深版本（如 16 米）；不指定则取钻孔档案当前孔深。
        explicit_depth = domain.to_number(values.get("引用孔深"))
        if explicit_depth is not None:
            reference_depth = explicit_depth
            depth_source = "申请指定"
        elif borehole is not None:
            reference_depth = domain.to_number(borehole.get("钻孔深度"))
            depth_source = "钻孔档案"
        else:
            return None, [f"项目「{project}」下不存在钻孔「{borehole_no}」，无法建单"]

        if reference_depth is None:
            return None, ["引用孔深无法解析，请按“16 米”形式填写"]

        version = (
            max(
                (
                    int(row.get("版本号", 0))
                    for row in rows
                    if str(row.get("所属项目", "")).strip() == project
                    and str(row.get("钻孔编号", "")).strip() == borehole_no
                ),
                default=0,
            )
            + 1
        )
        snapshot, errors = domain.build_snapshot(project, borehole_no, reference_depth)
        # 草稿允许先建单再修订：越界等错误保留在草稿里，提交核验时再拦截。

        entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
        entry.update(
            {
                # 同号跨项目（东岸/西岸 ZK-12）时编号必须带项目，否则两孔首单都叫 V1 会撞号。
                "确认单编号": f"LC-{project}-{borehole_no}-V{version}",
                "所属项目": project,
                "钻孔编号": borehole_no,
                "版本号": version,
                "引用孔深": reference_depth,
                "孔深来源": depth_source,
                "核验结论": "；".join(errors) if errors else "草稿待核验",
                "签收人": values.get("签收人", ""),
                "签收时间": "",
                "备注说明": values.get("备注说明", ""),
            }
        )
        entry["status"] = "草稿"
        entry["pending"] = True
        entry["abnormal"] = bool(errors)
        entry["快照"] = snapshot
        entry["待解错误"] = errors
        rows.append(entry)
        return entry, []

    def run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            return self._run_action(entry_id, action, values or {})

    def _run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        if action == "作废确认单":
            if entry["status"] == "已签收":
                return None, "已签收确认单不可作废，只能新建版本重新确认"
            entry["status"] = "已作废"
            entry["pending"] = False
            entry["abnormal"] = True
            return entry, "确认单已作废"

        if action == "修改草稿":
            return self._revise_draft(entry, values)

        if action == "提交核验":
            return self._submit(entry, values)

        return None, f"动作「{action}」暂未实现"

    def _revise_draft(
        self,
        entry: dict[str, Any],
        values: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str]:
        if entry["status"] not in ("草稿", "核验不通过"):
            return None, "只有草稿或核验不通过的确认单允许修改"
        project = entry["所属项目"]
        borehole_no = entry["钻孔编号"]

        seq = domain.to_number(values.get("分界层序"))
        new_bottom = domain.to_number(values.get("新层底深度"))
        if seq is None or new_bottom is None:
            return None, "请填写分界层序和新层底深度（按“9 米”形式）"

        # 先在局部计算候选分层，任何拒绝都不改动已落库快照，避免脏数据。
        candidate_layers = [dict(layer) for layer in entry["快照"].get("分层版本", [])]
        target = next((layer for layer in candidate_layers if layer["层序编号"] == int(seq)), None)
        if target is None:
            return None, f"草稿中没有第{int(seq)}层，无法修改分界"
        target["层底深度"] = new_bottom

        reference_depth = float(entry["引用孔深"])
        candidate_snapshot, errors = domain.build_snapshot_from_layers(
            project, borehole_no, reference_depth, candidate_layers
        )

        # 终孔之后已冻结的土样归层，不允许被草稿改动。
        locked = domain.sample_locked_layers(project, borehole_no)
        reassigned = []
        for item in candidate_snapshot["土样归层"]:
            if item["样品编号"] in locked and locked[item["样品编号"]] != item["归层层序"]:
                reassigned.append(
                    f"{item['样品编号']}（已签收归第{locked[item['样品编号']]}层，"
                    f"草稿改为第{item['归层层序']}层）"
                )
        if reassigned:
            return None, "已签收土样的归层不得改变：" + "、".join(reassigned)

        # 校验全部通过才写回。
        entry["快照"] = candidate_snapshot
        if values.get("备注说明"):
            entry["备注说明"] = str(values["备注说明"]).strip()
        entry["待解错误"] = errors
        entry["核验结论"] = "；".join(errors) if errors else "草稿待核验"
        entry["abnormal"] = bool(errors)
        return entry, "草稿分界已更新，土样归层已按新区间重算"

    def _submit(
        self,
        entry: dict[str, Any],
        values: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str]:
        if entry["status"] == "已签收":
            return None, "确认单已签收，不能重复核验"
        project = entry["所属项目"]
        borehole_no = entry["钻孔编号"]
        reference_depth = float(entry["引用孔深"])

        # 以草稿自身的分层版本为准（保留 7→9 这类分界修订），
        # 土样实时按项目重新拉取，跨项目同号孔的土样始终被隔离。
        candidate, errors = domain.build_snapshot_from_layers(
            project, borehole_no, reference_depth, entry["快照"].get("分层版本", [])
        )
        if not errors:
            entry["快照"] = candidate
            entry["待解错误"] = []
            entry["status"] = "已签收"
            entry["pending"] = False
            entry["abnormal"] = False
            entry["核验结论"] = (
                f"核验通过：引用孔深 {reference_depth:g} 米，"
                f"共 {len(candidate['分层版本'])} 个分层、"
                f"{len(candidate['土样归层'])} 个土样"
            )
            entry["签收时间"] = values.get("签收时间") or _now()
            if values.get("签收人"):
                entry["签收人"] = str(values["签收人"]).strip()
            elif not entry.get("签收人"):
                entry["签收人"] = "地质员"
            return entry, (
                f"确认单 {entry['确认单编号']} 已按 {reference_depth:g} 米孔深签收，"
                "分层与土样归层快照已冻结"
            )

        entry["快照"] = candidate
        entry["待解错误"] = errors
        entry["核验结论"] = "；".join(errors)
        entry["status"] = "核验不通过"
        entry["abnormal"] = True
        return None, "分层核验未通过：" + "；".join(errors)


def _now() -> str:
    from datetime import date

    return date.today().isoformat()
