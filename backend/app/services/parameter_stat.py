"""参数统计领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class ParameterStatService(BaseModuleService):
    MODULE = "parameter_stat"
    ENTITY = "统计成果"
    OPERATION_TERM = "提交统计"
    ACTION_HOLD = None
    LIST_FIELDS = ["统计范围", "参数名称", "样本数量", "最大值", "最小值", "标准差", "统计人", "备注说明"]
    REQUIRED_FIELDS = ["统计范围", "参数名称", "样本数量"]
    STATUS_ORDER = ["待统计", "已统计", "已复核", "需修正"]
    ACTION_RULES = {"提交统计": "已统计", "复核通过": "已复核", "申请修正": "需修正"}
    NEGATIVE_ACTIONS = []
