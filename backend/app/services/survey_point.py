"""测绘布点领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class SurveyPointService(BaseModuleService):
    MODULE = "survey_point"
    ENTITY = "测点档案"
    OPERATION_TERM = "确认测点"
    ACTION_HOLD = None
    LIST_FIELDS = ["测点编号", "所属项目", "坐标X", "坐标Y", "高程", "测点类型", "布设人", "备注说明"]
    REQUIRED_FIELDS = ["测点编号", "所属项目", "坐标X"]
    STATUS_ORDER = ["待布设", "已布设", "已复测", "已废弃"]
    ACTION_RULES = {"确认测点": "已布设", "复测坐标": "已复测", "废弃测点": "已废弃"}
    NEGATIVE_ACTIONS = []
