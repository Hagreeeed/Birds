# 🧠 Training Service — Інструкція (CPU / GPU ендпоінти)

## Структура сервісу

```
trainer/
├── app/
│   ├── __init__.py
│   ├── main.py                      ← точка входу FastAPI
│   ├── core/
│   │   ├── __init__.py
│   │   ├── config.py                ← налаштування через pydantic-settings
│   │   └── lifespan.py              ← startup / shutdown
│   ├── api/
│   │   ├── __init__.py
│   │   └── v1/
│   │       ├── __init__.py
│   │       ├── router.py
│   │       └── endpoints/
│   │           ├── __init__.py
│   │           └── train.py         ← POST /train/cpu, /train/gpu, GET /train/status
│   ├── schemas/
│   │   ├── __init__.py
│   │   └── train.py                 ← TrainRequest, TrainResponse, RunStatusResponse
│   ├── services/
│   │   ├── __init__.py
│   │   ├── trainer.py               ← логіка тренування
│   │   └── run_manager.py           ← менеджер фонових запусків
│   └── db/
│       ├── __init__.py
│       └── connection.py
├── Dockerfile.cpu
├── Dockerfile.gpu
├── .env.example
└── requirements.txt
```

---

## .env.example

```env
# Database
DB_HOST=db
DB_PORT=5432
DB_NAME=birds
DB_USER=birds
DB_PASSWORD=birds

# Paths
PHOTOS_DIR=/app/dataset
MODELS_DIR=/app/models

# Training defaults (можна перевизначити в тілі запиту)
DEFAULT_EPOCHS=20
DEFAULT_BATCH_SIZE=32
DEFAULT_LR=0.0001
DEFAULT_VAL_SPLIT=0.15

# App
APP_ENV=production
LOG_LEVEL=info
```

---

## requirements.txt

```
fastapi>=0.110.0
uvicorn[standard]>=0.29.0
pydantic-settings>=2.2.0
psycopg2-binary>=2.9.9
torch>=2.2.0
torchvision>=0.17.0
timm>=0.9.12
Pillow>=10.0.0
python-multipart>=0.0.9
```

---

## Dockerfile.cpu

```dockerfile
FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev gcc \
    && rm -rf /var/lib/apt/lists/*

# CPU версія torch — набагато легша (~700MB vs ~5GB з CUDA)
RUN pip install --no-cache-dir \
    torch==2.2.0+cpu torchvision==0.17.0+cpu \
    --index-url https://download.pytorch.org/whl/cpu

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8001

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
```

---

## Dockerfile.gpu

```dockerfile
FROM pytorch/pytorch:2.2.0-cuda12.1-cudnn8-runtime

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev gcc \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV TORCH_HOME=/app/.cache/torch

EXPOSE 8001

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
```

---

## app/core/config.py

```python
from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache

class Settings(BaseSettings):
    # Database
    db_host: str
    db_port: int = 5432
    db_name: str
    db_user: str
    db_password: str

    # Paths
    photos_dir: str = '/app/dataset'
    models_dir: str = '/app/models'

    # Training defaults
    default_epochs:     int   = 20
    default_batch_size: int   = 32
    default_lr:         float = 0.0001
    default_val_split:  float = 0.15

    # App
    app_env:   str = 'production'
    log_level: str = 'info'

    @property
    def db_url(self) -> str:
        return (
            f"postgresql://{self.db_user}:{self.db_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )

    model_config = SettingsConfigDict(
        env_file='.env',
        env_file_encoding='utf-8',
        case_sensitive=False,
    )

@lru_cache
def get_settings() -> Settings:
    return Settings()
```

---

## app/db/connection.py

```python
import psycopg2
from psycopg2.pool import SimpleConnectionPool
from app.core.config import get_settings

_pool: SimpleConnectionPool | None = None

def init_pool():
    global _pool
    settings = get_settings()
    _pool = SimpleConnectionPool(minconn=1, maxconn=10, dsn=settings.db_url)

def get_conn():
    if _pool is None:
        raise RuntimeError('Connection pool not initialized')
    return _pool.getconn()

def release_conn(conn):
    if _pool:
        _pool.putconn(conn)

def close_pool():
    if _pool:
        _pool.closeall()
```

---

## app/schemas/train.py

```python
from pydantic import BaseModel, Field
from typing import Optional
from enum import Enum

class DeviceType(str, Enum):
    cpu  = 'cpu'
    cuda = 'cuda'

class TrainRequest(BaseModel):
    epochs:     int   = Field(default=20,     ge=1,   le=200)
    batch_size: int   = Field(default=32,     ge=4,   le=256)
    lr:         float = Field(default=0.0001, gt=0.0, lt=1.0)
    val_split:  float = Field(default=0.15,   gt=0.0, lt=0.5)

class TrainStartResponse(BaseModel):
    run_id:  int
    device:  DeviceType
    status:  str = 'started'
    message: str

class EpochMetric(BaseModel):
    epoch:        int
    train_loss:   float
    val_loss:     float
    val_accuracy: float

class RunStatusResponse(BaseModel):
    run_id:           int
    status:           str        # running / done / failed
    device:           str
    current_epoch:    Optional[int]   = None
    total_epochs:     Optional[int]   = None
    best_val_accuracy: Optional[float] = None
    best_epoch:       Optional[int]   = None
    model_path:       Optional[str]   = None
    epochs_history:   list[EpochMetric] = []
```

---

## app/services/run_manager.py

```python
import asyncio
from typing import Literal
from app.db.connection import get_conn, release_conn
import logging

logger = logging.getLogger(__name__)

# Зберігаємо asyncio.Task щоб можна було перевірити чи живий
_active_tasks: dict[int, asyncio.Task] = {}

def register_task(run_id: int, task: asyncio.Task):
    _active_tasks[run_id] = task

def is_running(run_id: int) -> bool:
    task = _active_tasks.get(run_id)
    return task is not None and not task.done()

def get_run_status(run_id: int) -> dict | None:
    conn = get_conn()
    try:
        cur = conn.cursor()

        # Основна інфо про запуск
        cur.execute("""
            SELECT id, status, device, epochs, best_val_accuracy,
                   best_epoch, model_path
            FROM training_runs
            WHERE id = %s
        """, (run_id,))
        row = cur.fetchone()
        if not row:
            return None

        run = {
            'run_id':             row[0],
            'status':             row[1],
            'device':             row[2],
            'total_epochs':       row[3],
            'best_val_accuracy':  row[4],
            'best_epoch':         row[5],
            'model_path':         row[6],
            'current_epoch':      None,
            'epochs_history':     [],
        }

        # Метрики по епохах
        cur.execute("""
            SELECT epoch, train_loss, val_loss, val_accuracy
            FROM training_epochs
            WHERE run_id = %s
            ORDER BY epoch
        """, (run_id,))
        history = cur.fetchall()
        run['epochs_history'] = [
            {'epoch': r[0], 'train_loss': r[1],
             'val_loss': r[2], 'val_accuracy': r[3]}
            for r in history
        ]
        if history:
            run['current_epoch'] = history[-1][0]

        return run
    finally:
        release_conn(conn)

def get_all_runs() -> list[dict]:
    conn = get_conn()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT id, status, device, epochs, best_val_accuracy,
                   best_epoch, model_path, started_at, finished_at
            FROM training_runs
            ORDER BY started_at DESC
        """)
        rows = cur.fetchall()
        return [
            {
                'run_id':            r[0],
                'status':            r[1],
                'device':            r[2],
                'epochs':            r[3],
                'best_val_accuracy': r[4],
                'best_epoch':        r[5],
                'model_path':        r[6],
                'started_at':        str(r[7]),
                'finished_at':       str(r[8]) if r[8] else None,
            }
            for r in rows
        ]
    finally:
        release_conn(conn)
```

---

## app/services/trainer.py

```python
import os
import torch
import torch.nn as nn
import timm
from torch.utils.data import DataLoader, random_split
from datetime import datetime
from tqdm import tqdm
from app.core.config import get_settings
from app.db.connection import get_conn, release_conn
import logging

logger = logging.getLogger(__name__)

# --- Dataset і Transforms (inline для компактності) ---

from torchvision import transforms
from torch.utils.data import Dataset
from PIL import Image
import psycopg2

NORMALIZE = transforms.Normalize(
    mean=[0.485, 0.456, 0.406],
    std=[0.229, 0.224, 0.225],
)

TRAIN_TRANSFORM = transforms.Compose([
    transforms.Resize(256),
    transforms.RandomCrop(224),
    transforms.RandomHorizontalFlip(),
    transforms.ColorJitter(brightness=0.2, contrast=0.2, saturation=0.2),
    transforms.RandomRotation(15),
    transforms.ToTensor(),
    NORMALIZE,
])

VAL_TRANSFORM = transforms.Compose([
    transforms.Resize(256),
    transforms.CenterCrop(224),
    transforms.ToTensor(),
    NORMALIZE,
])

class BirdDataset(Dataset):
    def __init__(self, db_url: str, photos_dir: str, transform=None):
        self.photos_dir = photos_dir
        self.transform  = transform

        conn = psycopg2.connect(db_url)
        cur  = conn.cursor()
        cur.execute("""
            SELECT p.local_path, p.species_id
            FROM photos p
            JOIN species s ON s.id = p.species_id
            WHERE p.is_corrupted = FALSE
              AND p.downloaded   = TRUE
              AND s.is_active    = TRUE
            ORDER BY p.species_id
        """)
        rows = cur.fetchall()
        conn.close()

        species_ids         = sorted(set(r[1] for r in rows))
        self.class_to_idx   = {sid: idx for idx, sid in enumerate(species_ids)}
        self.idx_to_species = {idx: sid for sid, idx in self.class_to_idx.items()}
        self.samples        = [
            (os.path.join(photos_dir, row[0]), self.class_to_idx[row[1]])
            for row in rows
        ]

    def __len__(self):       return len(self.samples)
    def __getitem__(self, i):
        path, label = self.samples[i]
        img = Image.open(path).convert('RGB')
        return (self.transform(img) if self.transform else img), label

    @property
    def num_classes(self): return len(self.class_to_idx)


# --- DB helpers ---

def _create_run(db_url, device, epochs, batch_size, lr, val_split, num_classes) -> int:
    conn = psycopg2.connect(db_url)
    cur  = conn.cursor()
    cur.execute("""
        INSERT INTO training_runs
            (device, epochs, batch_size, learning_rate,
             val_split, model_name, num_classes, status)
        VALUES (%s, %s, %s, %s, %s, 'efficientnetv2_s', %s, 'running')
        RETURNING id
    """, (device, epochs, batch_size, lr, val_split, num_classes))
    run_id = cur.fetchone()[0]
    conn.commit()
    conn.close()
    return run_id

def _save_epoch(db_url, run_id, epoch, train_loss, val_loss, val_acc):
    conn = psycopg2.connect(db_url)
    cur  = conn.cursor()
    cur.execute("""
        INSERT INTO training_epochs (run_id, epoch, train_loss, val_loss, val_accuracy)
        VALUES (%s, %s, %s, %s, %s)
    """, (run_id, epoch, train_loss, val_loss, val_acc))
    conn.commit()
    conn.close()

def _finish_run(db_url, run_id, best_acc, best_epoch, model_path, mapping_path):
    conn = psycopg2.connect(db_url)
    cur  = conn.cursor()
    cur.execute("""
        UPDATE training_runs SET
            finished_at       = NOW(),
            best_val_accuracy = %s,
            best_epoch        = %s,
            model_path        = %s,
            mapping_path      = %s,
            status            = 'done'
        WHERE id = %s
    """, (best_acc, best_epoch, model_path, mapping_path, run_id))
    conn.commit()
    conn.close()

def _fail_run(db_url, run_id, error: str):
    conn = psycopg2.connect(db_url)
    cur  = conn.cursor()
    cur.execute("""
        UPDATE training_runs SET
            finished_at = NOW(),
            status      = 'failed',
            error_msg   = %s
        WHERE id = %s
    """, (error, run_id))
    conn.commit()
    conn.close()


# --- Головна функція тренування ---

async def run_training(
    run_id:     int,
    device_str: str,       # 'cpu' або 'cuda'
    epochs:     int,
    batch_size: int,
    lr:         float,
    val_split:  float,
):
    settings = get_settings()
    db_url   = settings.db_url

    try:
        device = torch.device(device_str)
        logger.info(f'[run {run_id}] Starting on {device}')

        # Dataset
        full_ds  = BirdDataset(db_url, settings.photos_dir, transform=TRAIN_TRANSFORM)
        val_size = int(len(full_ds) * val_split)
        train_ds, val_ds = torch.utils.data.random_split(
            full_ds, [len(full_ds) - val_size, val_size]
        )
        val_ds.dataset.transform = VAL_TRANSFORM

        # num_workers=0 для CPU щоб не було overhead на малих датасетах
        nw = 0 if device_str == 'cpu' else 4
        train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True,  num_workers=nw)
        val_loader   = DataLoader(val_ds,   batch_size=batch_size, shuffle=False, num_workers=nw)

        # Модель
        model = timm.create_model(
            'efficientnetv2_s', pretrained=True, num_classes=full_ds.num_classes
        ).to(device)

        # Шляхи збереження
        os.makedirs(settings.models_dir, exist_ok=True)
        ts           = datetime.now().strftime('%Y%m%d_%H%M%S')
        model_path   = os.path.join(settings.models_dir, f'model_{ts}.pth')
        mapping_path = os.path.join(settings.models_dir, f'mapping_{ts}.pth')
        torch.save(full_ds.idx_to_species, mapping_path)

        optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)
        criterion = nn.CrossEntropyLoss()

        best_val_acc = 0.0
        best_epoch   = 0

        for epoch in range(1, epochs + 1):
            # Train
            model.train()
            train_loss = 0.0
            for images, labels in train_loader:
                images, labels = images.to(device), labels.to(device)
                optimizer.zero_grad()
                loss = criterion(model(images), labels)
                loss.backward()
                optimizer.step()
                train_loss += loss.item()

            scheduler.step()

            # Validation
            model.eval()
            correct = total = val_loss = 0
            with torch.no_grad():
                for images, labels in val_loader:
                    images, labels = images.to(device), labels.to(device)
                    out      = model(images)
                    val_loss += criterion(out, labels).item()
                    correct  += out.max(1)[1].eq(labels).sum().item()
                    total    += labels.size(0)

            val_acc    = correct / total
            t_loss_avg = train_loss / len(train_loader)
            v_loss_avg = val_loss   / len(val_loader)

            logger.info(
                f'[run {run_id}] Epoch {epoch}/{epochs} '
                f'train_loss={t_loss_avg:.4f} val_loss={v_loss_avg:.4f} val_acc={val_acc:.4f}'
            )

            # Зберігаємо метрики епохи в БД
            _save_epoch(db_url, run_id, epoch, t_loss_avg, v_loss_avg, val_acc)

            # Зберігаємо модель тільки якщо покращилась
            if val_acc > best_val_acc:
                best_val_acc = val_acc
                best_epoch   = epoch
                torch.save(model.state_dict(), model_path)
                logger.info(f'[run {run_id}] New best model saved (acc={val_acc:.4f})')

        _finish_run(db_url, run_id, best_val_acc, best_epoch, model_path, mapping_path)
        logger.info(f'[run {run_id}] Done. Best acc={best_val_acc:.4f} (epoch {best_epoch})')

    except Exception as e:
        logger.exception(f'[run {run_id}] Training failed: {e}')
        _fail_run(db_url, run_id, str(e))
        raise
```

---

## app/api/v1/endpoints/train.py

```python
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
```

---

## app/api/v1/router.py

```python
from fastapi import APIRouter
from app.api.v1.endpoints import train

router = APIRouter(prefix='/v1')
router.include_router(train.router, prefix='/train', tags=['Training'])
```

---

## app/core/lifespan.py

```python
from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.db.connection import init_pool, close_pool
import logging

logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info('Initializing DB connection pool...')
    init_pool()
    yield
    logger.info('Shutting down...')
    close_pool()
```

---

## app/main.py

```python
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
```

---

## БД — нові поля

```sql
ALTER TABLE training_runs ADD COLUMN IF NOT EXISTS device    VARCHAR(10);
ALTER TABLE training_runs ADD COLUMN IF NOT EXISTS error_msg TEXT;
```

---

## Docker Compose

```yaml
trainer-cpu:
  build:
    context: ./trainer
    dockerfile: Dockerfile.cpu
  depends_on:
    - db
  ports:
    - '8001:8001'
  volumes:
    - ./dataset:/app/dataset
    - ./models:/app/models
  env_file:
    - ./trainer/.env
  restart: unless-stopped

trainer-gpu:
  build:
    context: ./trainer
    dockerfile: Dockerfile.gpu
  depends_on:
    - db
  ports:
    - '8002:8001'
  volumes:
    - ./dataset:/app/dataset
    - ./models:/app/models
    - trainer_cache:/app/.cache
  env_file:
    - ./trainer/.env
  deploy:
    resources:
      reservations:
        devices:
          - driver: nvidia
            count: 1
            capabilities: [gpu]
  restart: unless-stopped

volumes:
  trainer_cache:
```

> Запускаєш тільки той сервіс який потрібен:
> ```bash
> docker compose up trainer-cpu   # тільки CPU
> docker compose up trainer-gpu   # тільки GPU
> ```

---

## Ендпоінти

| Метод | URL | Опис |
|-------|-----|------|
| `POST` | `/api/v1/train/cpu` | Запустити тренування на CPU |
| `POST` | `/api/v1/train/gpu` | Запустити тренування на GPU |
| `GET`  | `/api/v1/train/status/{run_id}` | Статус конкретного запуску + метрики епох |
| `GET`  | `/api/v1/train/runs` | Історія всіх запусків |
| `GET`  | `/health` | Статус сервісу + чи доступна CUDA |
| `GET`  | `/docs` | Swagger UI |

---

## Приклад запиту і відповіді

```bash
# Запуск на GPU
curl -X POST http://localhost:8001/api/v1/train/gpu \
  -H 'Content-Type: application/json' \
  -d '{"epochs": 25, "batch_size": 64, "lr": 0.0001}'

# Відповідь
{
  "run_id": 7,
  "device": "cuda",
  "status": "started",
  "message": "Тренування запущено на CUDA. Перевіряй статус: GET /api/v1/train/status/7"
}

# Перевірка статусу
curl http://localhost:8001/api/v1/train/status/7

# Відповідь під час тренування
{
  "run_id": 7,
  "status": "running",
  "device": "cuda",
  "current_epoch": 5,
  "total_epochs": 25,
  "best_val_accuracy": 0.7823,
  "best_epoch": 4,
  "model_path": null,
  "epochs_history": [
    {"epoch": 1, "train_loss": 2.14, "val_loss": 1.98, "val_accuracy": 0.42},
    {"epoch": 2, "train_loss": 1.73, "val_loss": 1.61, "val_accuracy": 0.56},
    ...
  ]
}
```
