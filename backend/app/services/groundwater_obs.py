"""水文观测领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class GroundwaterObsService(BaseModuleService):
    MODULE = "groundwater_obs"
    ENTITY = "水文记录"
    OPERATION_TERM = "确认记录"
    ACTION_HOLD = None
    LIST_FIELDS = ["钻孔编号", "初见水位", "稳定水位", "观测日期", "水温数据", "观测人", "水位状态", "备注说明"]
    REQUIRED_FIELDS = ["钻孔编号", "初见水位", "稳定水位"]
    STATUS_ORDER = ["待观测", "已观测", "已确认", "异常水位"]
    ACTION_RULES = {"确认记录": "已观测", "复测水位": "已确认", "标记异常": "异常水位"}
    NEGATIVE_ACTIONS = []
