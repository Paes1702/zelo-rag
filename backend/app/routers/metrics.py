from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.deps import get_current_tenant_from_session
from app.services.metrics_service import MetricsService

router = APIRouter(prefix="/metrics", tags=["metrics"])


@router.get("")
async def get_metrics(tenant=Depends(get_current_tenant_from_session), db: AsyncSession = Depends(get_db)):
    return await MetricsService(db).summary(tenant.id)
