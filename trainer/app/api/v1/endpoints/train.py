import asyncio
import torch
from fastapi import APIRouter, HTTPException, BackgroundTasks
from app.schemas.train import (
    TrainRequest, TrainStartResponse, RunStatusResponse, DeviceType
)
from app.services.trainer import run_training, _create_run
from app.services.run_manager import (
    register_task, is_running, get_run_status, get_all_runs
)
from app.core.config import get_settings
import psycopg2

router = APIRouter()

def _start_training(device_str: str, body: TrainRequest) -> TrainStartResponse:
    settings = get_settings()

    # Перевіряємо чи немає вже активного тренування
    runs = get_all_runs()
    for run in runs:
        if run['status'] == 'running':
            raise HTTPException(
                status_code=409,
                detail=f'Тренування вже запущено (run_id={run["run_id"]}). '
                       f'Дочекайся завершення або перевір /train/status/{run["run_id"]}',
            )

    # Підраховуємо кількість класів
    conn = psycopg2.connect(settings.db_url)
    cur  = conn.cursor()
    cur.execute('SELECT COUNT(*) FROM species WHERE is_active = TRUE')
    num_classes = cur.fetchone()[0]
    conn.close()

    if num_classes == 0:
        raise HTTPException(status_code=422, detail='Немає активних видів для тренування')

    # Створюємо запис в БД
    run_id = _create_run(
        db_url=settings.db_url,
        device=device_str,
        epochs=body.epochs,
        batch_size=body.batch_size,
        lr=body.lr,
        val_split=body.val_split,
        num_classes=num_classes,
        test_split=body.test_split,
        image_size=body.image_size,
        augment=body.augment,
        sample_fraction=body.sample_fraction,
        early_stopping_patience=body.early_stopping_patience,
    )

    # Запускаємо тренування як asyncio Task (фоново)
    task = asyncio.create_task(
        run_training(
            run_id=run_id,
            device_str=device_str,
            epochs=body.epochs,
            batch_size=body.batch_size,
            lr=body.lr,
            val_split=body.val_split,
            test_split=body.test_split,
            image_size=body.image_size,
            augment=body.augment,
            sample_fraction=body.sample_fraction,
            early_stopping_patience=body.early_stopping_patience,
            early_stopping_min_delta=body.early_stopping_min_delta,
        )
    )
    register_task(run_id, task)

    return TrainStartResponse(
        run_id=run_id,
        device=DeviceType(device_str),
        status='started',
        message=f'Тренування запущено на {device_str.upper()}. '
                f'Перевіряй статус: GET /api/v1/train/status/{run_id}',
    )


@router.post('/cpu', response_model=TrainStartResponse, summary='Запустити тренування на CPU')
async def train_cpu(body: TrainRequest):
    return _start_training('cpu', body)


@router.post('/gpu', response_model=TrainStartResponse, summary='Запустити тренування на GPU (NVIDIA)')
async def train_gpu(body: TrainRequest):
    if not torch.cuda.is_available():
        raise HTTPException(
            status_code=422,
            detail='CUDA недоступна. Перевір що NVIDIA драйвери встановлені '
                   'і контейнер запущено з --gpus all. '
                   'Або використай POST /api/v1/train/cpu',
        )
    return _start_training('cuda', body)


@router.get('/status/{run_id}', response_model=RunStatusResponse, summary='Статус тренування')
async def get_status(run_id: int):
    status = get_run_status(run_id)
    if not status:
        raise HTTPException(status_code=404, detail=f'Run {run_id} не знайдено')
    return status


@router.get('/runs', summary='Історія всіх запусків')
async def list_runs():
    return get_all_runs()
