from fastapi import APIRouter
from app.api.v1.endpoints import train

router = APIRouter(prefix='/v1')
router.include_router(train.router, prefix='/train', tags=['Training'])
