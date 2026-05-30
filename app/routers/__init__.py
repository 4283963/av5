from __future__ import annotations

from fastapi import APIRouter

from app.routers.callback import router as callback_router
from app.routers.pay import router as pay_router
from app.routers.reconciliation import router as reconciliation_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(pay_router)
api_router.include_router(callback_router)
api_router.include_router(reconciliation_router)

__all__ = ["api_router"]
