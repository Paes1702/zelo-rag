from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.deps import get_tenant_by_admin_key
from app.services.metrics_service import MetricsService

router = APIRouter(prefix="/metrics", tags=["metrics"])


@router.get("")
async def get_metrics(tenant=Depends(get_tenant_by_admin_key), db: AsyncSession = Depends(get_db)):
    return await MetricsService(db).summary(tenant.id)
