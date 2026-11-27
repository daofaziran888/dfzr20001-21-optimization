"""业务路由汇总：所有模块共用一套资源路由，专项/流水线路由独立注册。

storage_routes 的固定路径（/api/storage/shippable 等）必须排在 resource 的
动态路径 /api/{module} 之前，否则会被动态路由抢先匹配。
"""
from __future__ import annotations

from app.routers import resource, storage_routes, pipeline_routes

ROUTERS = [storage_routes, resource, pipeline_routes]
