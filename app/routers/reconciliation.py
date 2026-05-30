from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_async_db
from app.models.reconciliation import DiscrepancyStatus
from app.schemas.reconciliation import (
    DiscrepancyListResponse,
    DiscrepancyQueryRequest,
    DiscrepancyResponse,
    ReconciliationRequest,
    ReconciliationResponse,
    ResolveDiscrepancyRequest,
)
from app.services.reconciliation_service import ReconciliationService

router = APIRouter(prefix="/reconciliation", tags=["对账管理"])


@router.post(
    "/run",
    summary="手动触发对账",
    response_model=ReconciliationResponse,
)
async def run_reconciliation(
    request: ReconciliationRequest,
    db: AsyncSession = Depends(get_async_db),
) -> ReconciliationResponse:
    service = ReconciliationService(db)
    batch_no, count = await service.reconcile(request.bill_date, request.channel)
    await db.commit()

    return ReconciliationResponse(
        batch_no=batch_no,
        bill_date=request.bill_date,
        channel=request.channel,
        discrepancy_count=count,
    )


@router.get(
    "/discrepancies",
    summary="查询对账差异列表",
    response_model=DiscrepancyListResponse,
)
async def query_discrepancies(
    bill_date: Optional[str] = Query(default=None, description="账单日期"),
    channel: Optional[str] = Query(default=None, description="支付渠道"),
    discrepancy_type: Optional[str] = Query(default=None, description="差异类型"),
    status: Optional[str] = Query(default=None, description="处理状态"),
    batch_no: Optional[str] = Query(default=None, description="批次号"),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_async_db),
) -> DiscrepancyListResponse:
    service = ReconciliationService(db)
    items, total = await service.query_discrepancies(
        bill_date=bill_date,
        channel=channel,
        discrepancy_type=discrepancy_type,
        status=status,
        batch_no=batch_no,
        offset=offset,
        limit=limit,
    )

    return DiscrepancyListResponse(
        items=[DiscrepancyResponse.model_validate(item) for item in items],
        total=total,
        offset=offset,
        limit=limit,
    )


@router.post(
    "/discrepancies/{discrepancy_id}/resolve",
    summary="处理对账差异",
    response_model=DiscrepancyResponse,
)
async def resolve_discrepancy(
    discrepancy_id: int,
    request: ResolveDiscrepancyRequest,
    db: AsyncSession = Depends(get_async_db),
) -> DiscrepancyResponse:
    service = ReconciliationService(db)
    discrepancy = await service.resolve_discrepancy(
        discrepancy_id=discrepancy_id,
        resolved_by=request.resolved_by,
        status=request.status,
        remark=request.remark,
    )
    await db.commit()

    return DiscrepancyResponse.model_validate(discrepancy)
