"""分层确认与终孔核对的共享领域逻辑。

只读取 store 中的钻孔档案、地层记录和土样档案，不在这里做任何写入；
写入仍由各领域服务在自己的事务里完成，保证路由层不做业务判断。

核验规则（与业务说明一一对应）：
1. 项目归属：同一孔号可跨项目出现，确认单只接纳所属项目内的地层和土样；
2. 层序连续：同孔地层的层序编号必须从 1 开始连续递增，不允许跳号；
3. 区间不重叠且不倒挂：层底深度必须严格递增；
4. 末层不越界：最深一层的层底深度不得超过本次确认所引用的孔深。
"""
from __future__ import annotations

from typing import Any

from app.store import store

BOREHOLE_MODULE = "borehole_record"
LAYER_MODULE = "stratum_layer"
SAMPLE_MODULE = "soil_sample"


def to_number(value: Any) -> float | None:
    """把“7 米”/“7”/“7.0”这类输入统一转成数值；无法解析时返回 None。"""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace("米", "").replace("m", "").replace("M", "")
    try:
        return float(text)
    except ValueError:
        return None


def find_borehole(project: str, borehole_no: str) -> dict[str, Any] | None:
    """按项目 + 孔号定位钻孔档案；同号跨项目时项目归属用于区分两岸的 ZK-12。"""
    return next(
        (
            row
            for row in store.rows(BOREHOLE_MODULE)
            if str(row.get("钻孔编号", "")).strip() == borehole_no
            and str(row.get("所属项目", "")).strip() == project
        ),
        None,
    )


def project_layers(project: str, borehole_no: str) -> list[dict[str, Any]]:
    """只取所属项目内、本孔的地层记录，其它项目同号钻孔的地层一律不接纳。"""
    return [
        row
        for row in store.rows(LAYER_MODULE)
        if str(row.get("所属钻孔", "")).strip() == borehole_no
        and str(row.get("所属项目", "")).strip() == project
    ]


def project_samples(project: str, borehole_no: str) -> list[dict[str, Any]]:
    """只取所属项目内、本孔的土样；西岸同号孔的土样不会混进东岸确认单。"""
    return [
        row
        for row in store.rows(SAMPLE_MODULE)
        if str(row.get("取样钻孔", "")).strip() == borehole_no
        and str(row.get("所属项目", "")).strip() == project
    ]


def ordered_layers(layers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按层序编号稳定排序，层序非数字时回退到原顺序。"""
    def sequence(row: dict[str, Any]) -> tuple[int, float]:
        raw = to_number(row.get("层序编号"))
        return (0, raw) if raw is not None else (1, 0.0)

    return sorted(layers, key=sequence)


def validate_layers(
    layers: list[dict[str, Any]],
    reference_depth: float,
) -> list[str]:
    """核验层序连续性、区间不重叠（含不倒挂）与末层不越界，返回错误清单。"""
    errors: list[str] = []
    if not layers:
        return ["所属项目下没有该孔的地层记录，无法确认分层"]

    ordered = ordered_layers(layers)
    sequences: list[int] = []
    bottoms: list[float] = []
    for index, row in enumerate(ordered, start=1):
        seq = to_number(row.get("层序编号"))
        if seq is None:
            errors.append(f"层序编号「{row.get('层序编号')}」不是有效数字")
            continue
        sequences.append(int(seq))
        bottom = to_number(row.get("层底深度"))
        if bottom is None:
            errors.append(f"第{int(seq)}层的层底深度「{row.get('层底深度')}」无法解析")
            continue
        bottoms.append(bottom)

    if sequences and sequences != list(range(1, len(sequences) + 1)):
        errors.append(
            "层序不连续：实际层序为 "
            + "、".join(str(seq) for seq in sequences)
            + "，应为 1…"
            + str(len(sequences))
            + " 连续编号"
        )

    for previous, current in zip(bottoms, bottoms[1:]):
        if current <= previous:
            errors.append(
                f"地层区间重叠或倒挂：层底深度 {previous:g} 米之后必须严格大于 {previous:g} 米"
            )

    if bottoms and max(bottoms) > reference_depth:
        errors.append(
            f"末层层底 {max(bottoms):g} 米越过引用孔深 {reference_depth:g} 米，第二层越界"
        )
    return errors


def assign_sample_layer(
    sample_depth: float,
    layer_bottoms: list[float],
) -> int | None:
    """按取样深度落在哪个 (上一层底, 本层底] 区间来归层；超过末层底则无法归层。"""
    for layer_no, bottom in enumerate(layer_bottoms, start=1):
        if sample_depth <= bottom:
            return layer_no
    return None


def build_snapshot(
    project: str,
    borehole_no: str,
    reference_depth: float,
) -> tuple[dict[str, Any], list[str]]:
    """基于当前地层/土样生成确认单快照（分层版本 + 土样归层）与核验错误。

    快照始终返回（即使末层越界），让草稿可以在保留分层的前提下修订；
    调用方依据错误列表决定能否签收。
    """
    layers = ordered_layers(project_layers(project, borehole_no))
    return build_snapshot_from_layers(project, borehole_no, reference_depth, layers)


def build_snapshot_from_layers(
    project: str,
    borehole_no: str,
    reference_depth: float,
    layer_rows: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[str]]:
    """按给定分层版本（如草稿修订后的分界）构建快照，土样仍实时按项目拉取。

    这样既保留草稿对分界的修订，又保证同号跨项目的土样隔离始终生效。
    """
    errors = validate_layers(layer_rows, reference_depth)

    layer_bottoms = [to_number(row["层底深度"]) for row in layer_rows]
    layer_snapshot = [
        {
            "层序编号": int(to_number(row["层序编号"]))
            if to_number(row["层序编号"]) is not None
            else row.get("层序编号"),
            "层底深度": to_number(row.get("层底深度")),
            "岩土名称": row.get("岩土名称", ""),
        }
        for row in layer_rows
    ]
    sample_snapshot = []
    for sample in project_samples(project, borehole_no):
        depth = to_number(sample.get("取样深度"))
        sample_snapshot.append(
            {
                "样品编号": sample.get("样品编号"),
                "取样深度": depth,
                "归层层序": assign_sample_layer(depth, layer_bottoms)
                if depth is not None
                else None,
            }
        )
    return {
        "分层版本": layer_snapshot,
        "土样归层": sample_snapshot,
    }, errors


def validate_frozen_snapshot(
    project: str,
    borehole_no: str,
    reference_depth: float,
    snapshot: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    """终孔时按确认单冻结的快照核验：区间规则 + 项目归属 + 土样齐全。

    返回（重算归层后的快照, 错误清单）。确认单怎么签收，终孔就在同一分界、
    同一孔深版本下复核，避免实时地层改动影响已冻结的归层。
    """
    layer_rows = snapshot.get("分层版本", [])
    errors = validate_layers(layer_rows, reference_depth)

    layer_bottoms = [to_number(row.get("层底深度")) for row in layer_rows]
    current_samples = project_samples(project, borehole_no)
    current_codes = {sample.get("样品编号") for sample in current_samples}
    frozen_codes = {item.get("样品编号") for item in snapshot.get("土样归层", [])}

    missing = current_codes - frozen_codes
    if missing:
        errors.append(
            "确认单之后新增了未归层土样：" + "、".join(sorted(str(c) for c in missing))
        )
    # 冻结单里若混入其它项目同号孔的土样，在此直接拦截。
    foreign = frozen_codes - current_codes
    if foreign:
        errors.append(
            "确认单包含非本项目土样：" + "、".join(sorted(str(c) for c in foreign))
        )

    rechecked = []
    for sample in current_samples:
        depth = to_number(sample.get("取样深度"))
        rechecked.append(
            {
                "样品编号": sample.get("样品编号"),
                "取样深度": depth,
                "归层层序": assign_sample_layer(depth, layer_bottoms)
                if depth is not None
                else None,
            }
        )
    return {"分层版本": layer_rows, "土样归层": rechecked}, errors


def sample_locked_layers(project: str, borehole_no: str) -> dict[str, int]:
    """终孔之后冻结的土样归层：样品编号 -> 层序。

    终孔回执签收前，允许不同版本确认单持有不同分界（S6 可在一单归第 2 层、
    另一单归第 1 层）；钻孔一旦已终孔，终孔回执冻结的归层即生效，
    之后再次修改任何草稿都不得改动这些已签收土样的归层。
    """
    borehole = find_borehole(project, borehole_no)
    if borehole is None or borehole.get("status") != "已终孔":
        return {}
    locked: dict[str, int] = {}
    for item in borehole.get("冻结归层", []):
        if item.get("归层层序") is not None:
            locked[item["样品编号"]] = item["归层层序"]
    return locked


def list_confirmations(project: str, borehole_no: str) -> list[dict[str, Any]]:
    """该项目该孔的全部确认单（含草稿与已签收），用于回执展示缺单情况。"""
    return [
        row
        for row in store.rows("layer_confirmation")
        if str(row.get("所属项目", "")).strip() == project
        and str(row.get("钻孔编号", "")).strip() == borehole_no
    ]


def latest_signed_confirmation(
    project: str,
    borehole_no: str,
) -> dict[str, Any] | None:
    signed = [
        row
        for row in list_confirmations(project, borehole_no)
        if row.get("status") == "已签收"
    ]
    return max(signed, key=lambda row: row["id"], default=None)
