"""物探测试领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class SeismicSurveyService(BaseModuleService):
    MODULE = "seismic_survey"
    ENTITY = "物探数据"
    OPERATION_TERM = "上传数据"
    ACTION_HOLD = None
    LIST_FIELDS = ["测线编号", "测试方法", "测线长度", "采集参数", "原始数据", "处理人", "测试日期", "备注说明"]
    REQUIRED_FIELDS = ["测线编号", "测试方法", "测线长度"]
    STATUS_ORDER = ["待采集", "已采集", "已处理", "异常测线"]
    ACTION_RULES = {"上传数据": "已采集", "处理数据": "已处理", "标记异常": "异常测线"}
    NEGATIVE_ACTIONS = []
