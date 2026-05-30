from __future__ import annotations

import asyncio
import contextlib
from datetime import datetime, timedelta

from loguru import logger

from app.database import db_manager
from app.models.order import PaymentChannel as PaymentChannelEnum
from app.services.reconciliation_service import ReconciliationService


class ReconciliationScheduler:
    def __init__(self) -> None:
        self._running = False
        self._task: asyncio.Task[None] | None = None  # type: ignore[type-arg]

    async def start(self) -> None:
        if self._running:
            logger.warning("Reconciliation scheduler is already running")
            return

        self._running = True
        self._task = asyncio.create_task(self._run_loop())
        logger.info("Reconciliation scheduler started")

    async def stop(self) -> None:
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        logger.info("Reconciliation scheduler stopped")

    async def _run_loop(self) -> None:
        while self._running:
            now = datetime.now()
            next_run = now.replace(hour=2, minute=0, second=0, microsecond=0)
            if now >= next_run:
                next_run = next_run + timedelta(days=1)

            wait_seconds = (next_run - now).total_seconds()
            logger.info(f"Next reconciliation at {next_run}, waiting {wait_seconds:.0f}s")

            try:
                await asyncio.sleep(wait_seconds)
            except asyncio.CancelledError:
                break

            if not self._running:
                break

            await self._execute_daily_reconciliation()

    async def _execute_daily_reconciliation(self) -> None:
        bill_date = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        logger.info(f"Starting daily reconciliation for {bill_date}")

        async with db_manager.async_session_scope() as session:
            try:
                service = ReconciliationService(session)
                total_discrepancies = 0

                for channel_type in PaymentChannelEnum:
                    try:
                        _, count = await service.reconcile(bill_date, channel_type)
                        total_discrepancies += count
                    except Exception as e:
                        logger.error(
                            f"Reconciliation failed for {channel_type} on {bill_date}: {str(e)}"
                        )

                await session.commit()
                logger.info(
                    f"Daily reconciliation completed for {bill_date}, "
                    f"total discrepancies: {total_discrepancies}"
                )

            except Exception as e:
                await session.rollback()
                logger.error(f"Daily reconciliation failed for {bill_date}: {str(e)}")


reconciliation_scheduler = ReconciliationScheduler()
