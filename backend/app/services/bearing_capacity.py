"""承载力分析领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class BearingCapacityService(BaseModuleService):
    MODULE = "bearing_capacity"
    ENTITY = "分析结果"
    OPERATION_TERM = "开始分析"
    ACTION_HOLD = None
    LIST_FIELDS = ["分析对象", "持力层深度", "承载力特征值", "变形模量", "分析依据", "分析人", "分析日期", "备注说明"]
    REQUIRED_FIELDS = ["分析对象", "持力层深度", "承载力特征值"]
    STATUS_ORDER = ["待分析", "分析中", "已提交", "已复核"]
    ACTION_RULES = {"开始分析": "分析中", "提交结果": "已提交", "复核通过": "已复核"}
    NEGATIVE_ACTIONS = []
