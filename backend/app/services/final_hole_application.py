"""终孔申请领域服务：终孔动作跨模块核对孔深、地层和土样。

钻班提交终孔深度后，系统核对该孔最新的已签收分层确认单：
- 没有已签收确认单时，回执点明本次终孔还差哪张确认单；
- 存在 16/18 米两个孔深版本时，回执写明实际在哪个孔深下核验；
- 申请显式指定确认单（如 16 米版）时，按该单引用孔深重算并指出越界层；
- 核验通过后，钻孔档案回填实际使用的孔深和确认单，归档可追溯。
"""
from __future__ import annotations

from typing import Any

from app.services import layer_domain as domain
from app.services.base import BaseModuleService
from app.store import store


class FinalHoleApplicationService(BaseModuleService):
    MODULE = "final_hole_application"
    ENTITY = "终孔申请"
    LIST_FIELDS = [
        "申请编号", "所属项目", "钻孔编号", "申报孔深", "指定确认单",
        "核验孔深", "核验确认单", "核验结论", "申请人", "申请时间",
    ]
    REQUIRED_FIELDS = ["所属项目", "钻孔编号", "申报孔深"]
    STATUS_ORDER = ["待核验", "核验不通过", "已通过", "已退回"]
    ACTION_RULES = {
        "提交终孔核对": "已通过",
        "退回申请": "已退回",
    }
    NEGATIVE_ACTIONS = ["退回申请"]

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
        declared = domain.to_number(values.get("申报孔深"))
        if declared is None:
            return None, ["申报孔深无法解析，请按“18 米”形式填写"]

        rows = store.rows(self.MODULE)
        seq = max((int(row.get("id", 0)) for row in rows), default=0) + 1
        entry = {"id": seq}
        entry.update(
            {
                "申请编号": f"FH-{borehole_no}-{seq}",
                "所属项目": project,
                "钻孔编号": borehole_no,
                "申报孔深": declared,
                "指定确认单": str(values.get("指定确认单", "")).strip(),
                "核验孔深": "",
                "核验确认单": "",
                "核验结论": "待核验",
                "申请人": values.get("申请人", "钻班"),
                "申请时间": values.get("申请时间", ""),
                "备注说明": values.get("备注说明", ""),
            }
        )
        entry["status"] = "待核验"
        entry["pending"] = True
        entry["abnormal"] = False
        rows.append(entry)
        return entry, []

    def run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        # 跨模块回写钻孔档案必须等本模块事务提交后再开新事务，避免 SQLite 嵌套锁。
        deferred: list[dict[str, Any]] = []
        with store.edit(self.MODULE):
            result = self._run_action(entry_id, action, values or {}, deferred)
        for payload in deferred:
            self._close_borehole(payload)
        return result

    def _run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any],
        deferred: list[dict[str, Any]] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

        if action == "退回申请":
            entry["status"] = "已退回"
            entry["pending"] = False
            entry["abnormal"] = True
            return entry, "终孔申请已退回"

        # 注意不能写 `deferred or []`：空列表是有效参数，or 会换成新对象导致回写丢失。
        return self._cross_check(entry, deferred if deferred is not None else [])

    def _cross_check(
        self,
        entry: dict[str, Any],
        deferred: list[dict[str, Any]],
    ) -> tuple[dict[str, Any] | None, str]:
        project = entry["所属项目"]
        borehole_no = entry["钻孔编号"]
        declared = float(entry["申报孔深"])

        if domain.find_borehole(project, borehole_no) is None:
            entry["status"] = "核验不通过"
            entry["abnormal"] = True
            entry["核验结论"] = f"项目「{project}」下不存在钻孔「{borehole_no}」"
            return None, entry["核验结论"]

        chosen, message = self._select_confirmation(entry, declared)
        if chosen is None:
            entry["status"] = "核验不通过"
            entry["abnormal"] = True
            entry["核验结论"] = message
            return None, message

        reference_depth = float(chosen["引用孔深"])
        # 在确认单引用的孔深版本、按其冻结快照重算分层与归层，越界会在这里被指出。
        snapshot, errors = domain.validate_frozen_snapshot(
            project, borehole_no, reference_depth, chosen.get("快照", {})
        )
        if errors:
            entry["status"] = "核验不通过"
            entry["abnormal"] = True
            entry["核验孔深"] = reference_depth
            entry["核验确认单"] = chosen["确认单编号"]
            entry["核验结论"] = (
                f"按确认单 {chosen['确认单编号']} 的 {reference_depth:g} 米孔深核验："
                + "；".join(errors)
            )
            return None, entry["核验结论"]

        if declared != reference_depth:
            entry["status"] = "核验不通过"
            entry["abnormal"] = True
            entry["核验孔深"] = reference_depth
            entry["核验确认单"] = chosen["确认单编号"]
            entry["核验结论"] = (
                f"申报孔深 {declared:g} 米与确认单 {chosen['确认单编号']} "
                f"引用孔深 {reference_depth:g} 米不一致，终孔请统一孔深版本"
            )
            return None, entry["核验结论"]

        # 核验通过：本申请先落结论，钻孔档案在事务提交后独立回写可追溯信息。
        entry["status"] = "已通过"
        entry["pending"] = False
        entry["abnormal"] = False
        entry["核验孔深"] = reference_depth
        entry["核验确认单"] = chosen["确认单编号"]
        entry["核验结论"] = (
            f"核验通过：在 {reference_depth:g} 米孔深下使用确认单 "
            f"{chosen['确认单编号']}，{len(snapshot['分层版本'])} 个分层、"
            f"{len(snapshot['土样归层'])} 个土样全部归层"
        )
        deferred.append(
            {
                "所属项目": entry["所属项目"],
                "钻孔编号": entry["钻孔编号"],
                "申请编号": entry["申请编号"],
                "确认单编号": chosen["确认单编号"],
                "引用孔深": reference_depth,
                "快照": snapshot,
            }
        )
        return entry, (
            f"终孔通过，实际使用孔深 {reference_depth:g} 米、确认单 "
            f"{chosen['确认单编号']}，已回写钻孔档案"
        )

    def _select_confirmation(
        self,
        entry: dict[str, Any],
        declared: float,
    ) -> tuple[dict[str, Any] | None, str]:
        project = entry["所属项目"]
        borehole_no = entry["钻孔编号"]
        confirmations = domain.list_confirmations(project, borehole_no)

        # 申请显式指定确认单：即使该单还是草稿/核验不通过，也按它的孔深版本重算，
        # 从而能就 16 米版本明确指出“第二层越界”。
        specified = entry.get("指定确认单", "")
        if specified:
            target = next(
                (row for row in confirmations if row["确认单编号"] == specified),
                None,
            )
            if target is None:
                return None, (
                    f"指定的确认单 {specified} 不属于项目「{project}」的钻孔 {borehole_no}，"
                    "西岸同号孔的单据不能用于本孔终孔"
                )
            return target, ""

        signed = domain.latest_signed_confirmation(project, borehole_no)
        if signed is None:
            available = "、".join(
                f"{row['确认单编号']}（{row['status']}，引用 {domain.to_number(row['引用孔深']):g} 米）"
                for row in confirmations
            ) or "无"
            return None, (
                f"钻孔 {borehole_no} 本次终孔缺少已签收的分层确认单；"
                f"现有确认单：{available}。请先完成分层签收再申请终孔"
            )
        return signed, ""

    def _close_borehole(self, payload: dict[str, Any]) -> None:
        """跨模块回写：钻孔档案记录实际使用的孔深、确认单和冻结归层。

        本方法在终孔申请事务提交之后由 run_action 调用，store.edit 会开全新
        连接，此时申请与确认单均已落盘可见，回写基于最新快照，不会丢更新。
        """
        with store.edit(domain.BOREHOLE_MODULE):
            borehole = domain.find_borehole(payload["所属项目"], payload["钻孔编号"])
            if borehole is None:
                return
            reference_depth = float(payload["引用孔深"])
            snapshot = payload["快照"]
            borehole["钻孔深度"] = reference_depth
            borehole["status"] = "已终孔"
            borehole["pending"] = False
            borehole["abnormal"] = False
            borehole["终孔孔深"] = reference_depth
            borehole["终孔确认单"] = payload["确认单编号"]
            borehole["终孔申请"] = payload["申请编号"]
            borehole["冻结归层"] = snapshot["土样归层"]
