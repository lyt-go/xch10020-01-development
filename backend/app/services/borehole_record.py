"""钻孔记录领域服务：终孔动作跨模块核对孔深、地层和土样。"""
from __future__ import annotations

from typing import Any

from app.services import layer_domain as domain
from app.services.base import BaseModuleService
from app.store import store


class BoreholeRecordService(BaseModuleService):
    MODULE = "borehole_record"
    ENTITY = "钻孔档案"
    OPERATION_TERM = "开始钻进"
    ACTION_HOLD = None
    LIST_FIELDS = ["钻孔编号", "所属项目", "钻孔深度", "孔口标高", "地下水水位", "钻探日期", "钻机型号", "备注说明"]
    REQUIRED_FIELDS = ["钻孔编号", "所属项目", "钻孔深度"]
    STATUS_ORDER = ["待开孔", "钻进中", "已终孔", "已封孔"]
    ACTION_RULES = {"开始钻进": "钻进中", "确认终孔": "已终孔", "执行封孔": "已封孔"}
    NEGATIVE_ACTIONS = []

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

        if action == "确认终孔":
            return self._confirm_final_hole(entry, values)

        target = self.ACTION_RULES[action]
        entry["status"] = target
        entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
        entry["abnormal"] = False
        return entry, f"{self.ENTITY}已{action}"

    def _confirm_final_hole(
        self,
        entry: dict[str, Any],
        values: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str]:
        project = str(entry.get("所属项目", "")).strip()
        borehole_no = str(entry.get("钻孔编号", "")).strip()
        current_depth = domain.to_number(entry.get("钻孔深度"))

        specified = str(values.get("指定确认单", "")).strip()
        if specified:
            chosen = next(
                (
                    row
                    for row in domain.list_confirmations(project, borehole_no)
                    if row["确认单编号"] == specified
                ),
                None,
            )
            if chosen is None:
                return None, f"指定的确认单 {specified} 不属于本孔，不能用于终孔核对"
        else:
            chosen = domain.latest_signed_confirmation(project, borehole_no)
            if chosen is None:
                existing = domain.list_confirmations(project, borehole_no)
                detail = "、".join(
                    f"{row['确认单编号']}（{row['status']}）" for row in existing
                ) or "无"
                return None, (
                    f"钻孔 {borehole_no} 终孔前缺少已签收的分层确认单（现有：{detail}），"
                    "请先在分层确认单模块完成签收"
                )

        reference_depth = float(chosen["引用孔深"])
        snapshot, errors = domain.validate_frozen_snapshot(
            project, borehole_no, reference_depth, chosen.get("快照", {})
        )
        if errors:
            return None, (
                f"按确认单 {chosen['确认单编号']} 的 {reference_depth:g} 米孔深核验未通过："
                + "；".join(errors)
            )

        if current_depth is not None and current_depth != reference_depth:
            return None, (
                f"档案孔深 {current_depth:g} 米与确认单 {chosen['确认单编号']} "
                f"引用孔深 {reference_depth:g} 米不一致，请先统一孔深版本"
            )

        entry["status"] = "已终孔"
        entry["pending"] = False
        entry["abnormal"] = False
        entry["钻孔深度"] = reference_depth
        entry["终孔孔深"] = reference_depth
        entry["终孔确认单"] = chosen["确认单编号"]
        entry["冻结归层"] = snapshot["土样归层"]
        return entry, (
            f"终孔核验通过：实际使用孔深 {reference_depth:g} 米、确认单 "
            f"{chosen['确认单编号']}，土样归层已冻结"
        )
