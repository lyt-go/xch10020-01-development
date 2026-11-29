"""土样采集领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class SoilSampleService(BaseModuleService):
    MODULE = "soil_sample"
    ENTITY = "土样档案"
    OPERATION_TERM = "登记样品"
    ACTION_HOLD = None
    LIST_FIELDS = ["样品编号", "所属项目", "取样钻孔", "取样深度", "样品类型", "取样方法", "取样人", "取样日期", "备注说明"]
    REQUIRED_FIELDS = ["样品编号", "所属项目", "取样钻孔", "取样深度"]
    STATUS_ORDER = ["待取样", "已取样", "已送检", "检测完成"]
    ACTION_RULES = {"登记样品": "已取样", "送检登记": "已送检", "确认结果": "检测完成"}
    NEGATIVE_ACTIONS = []
