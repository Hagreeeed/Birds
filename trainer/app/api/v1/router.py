from fastapi import APIRouter
from app.api.v1.endpoints import predict, train

router = APIRouter(prefix='/v1')
router.include_router(train.router, prefix='/train', tags=['Training'])
router.include_router(predict.router, prefix='/predict', tags=['Prediction'])
