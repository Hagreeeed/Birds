import os
import torch
import torch.nn as nn
import timm
from torch.utils.data import DataLoader, random_split
from datetime import datetime
from app.core.config import get_settings
from app.db.connection import get_conn, release_conn
import logging

logger = logging.getLogger(__name__)

# --- Dataset і Transforms ---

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
    """Dataset для тренування моделі.

    Адаптовано під існуючу схему БД:
    photos → observations (через observation_id) → species (через species_name = name).
    """
    def __init__(self, db_url: str, photos_dir: str, transform=None):
        self.photos_dir = photos_dir
        self.transform  = transform

        conn = psycopg2.connect(db_url)
        cur  = conn.cursor()
        # Працюємо через існуючу схему: photos → observations → species
        cur.execute("""
            SELECT p.local_path, s.id AS species_id
            FROM photos p
            JOIN observations o ON o.id = p.observation_id
            JOIN species s ON s.name = o.species_name
            WHERE p.downloaded = TRUE
              AND s.is_active = TRUE
              AND p.local_path IS NOT NULL
            ORDER BY s.id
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

            val_acc    = correct / total if total > 0 else 0.0
            t_loss_avg = train_loss / len(train_loader) if len(train_loader) > 0 else 0.0
            v_loss_avg = val_loss   / len(val_loader)   if len(val_loader) > 0   else 0.0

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
