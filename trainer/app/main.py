import logging
from fastapi import FastAPI
from app.core.lifespan import lifespan
from app.core.config import get_settings
from app.api.v1.router import router as v1_router

logging.basicConfig(level=logging.INFO)

settings = get_settings()

app = FastAPI(
    title='🧠 Bird Training Service',
    description='Сервіс тренування моделі розпізнавання птахів',
    version='1.0.0',
    lifespan=lifespan,
    docs_url='/docs',
    redoc_url='/redoc',
)

app.include_router(v1_router, prefix='/api')

@app.get('/health', tags=['System'])
async def health():
    import torch
    return {
        'status':         'ok',
        'env':            settings.app_env,
        'cuda_available': torch.cuda.is_available(),
        'cuda_device':    torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
    }
