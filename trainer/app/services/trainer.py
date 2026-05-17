import os
import torch
import torch.nn as nn
import timm
from torch.utils.data import DataLoader, Subset, random_split
from datetime import datetime
from app.core.config import get_settings
import logging

logger = logging.getLogger(__name__)

# --- Dataset і Transforms ---

from torchvision import transforms
from torch.utils.data import Dataset
from PIL import Image
import psycopg2

MODEL_NAME = 'tf_efficientnetv2_s'
DEFAULT_IMAGE_SIZE = 224

NORMALIZE = transforms.Normalize(
    mean=[0.485, 0.456, 0.406],
    std=[0.229, 0.224, 0.225],
)

def build_transforms(image_size: int = DEFAULT_IMAGE_SIZE, augment: bool = True):
    resize_size = int(image_size * 1.15)
    train_steps = [transforms.Resize(resize_size)]
    if augment:
        train_steps.extend([
            transforms.RandomCrop(image_size),
            transforms.RandomHorizontalFlip(),
            transforms.ColorJitter(brightness=0.2, contrast=0.2, saturation=0.2),
            transforms.RandomRotation(15),
        ])
    else:
        train_steps.append(transforms.CenterCrop(image_size))

    train_steps.extend([transforms.ToTensor(), NORMALIZE])
    val_steps = [
        transforms.Resize(resize_size),
        transforms.CenterCrop(image_size),
        transforms.ToTensor(),
        NORMALIZE,
    ]
    return transforms.Compose(train_steps), transforms.Compose(val_steps)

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


class TransformedSubset(Dataset):
    def __init__(self, subset: Subset, transform):
        self.subset = subset
        self.transform = transform

    def __len__(self): return len(self.subset)

    def __getitem__(self, i):
        path, label = self.subset.dataset.samples[self.subset.indices[i]]
        img = Image.open(path).convert('RGB')
        return self.transform(img), label


# --- DB helpers ---

def _ensure_training_schema(db_url):
    conn = psycopg2.connect(db_url)
    cur  = conn.cursor()
    cur.execute("""
        ALTER TABLE training_runs
            ADD COLUMN IF NOT EXISTS test_split FLOAT,
            ADD COLUMN IF NOT EXISTS image_size INT,
            ADD COLUMN IF NOT EXISTS augment BOOLEAN,
            ADD COLUMN IF NOT EXISTS early_stopping_patience INT,
            ADD COLUMN IF NOT EXISTS stopped_early BOOLEAN DEFAULT FALSE,
            ADD COLUMN IF NOT EXISTS charts_path TEXT,
            ADD COLUMN IF NOT EXISTS test_loss FLOAT,
            ADD COLUMN IF NOT EXISTS test_accuracy FLOAT,
            ADD COLUMN IF NOT EXISTS test_top5_accuracy FLOAT,
            ADD COLUMN IF NOT EXISTS test_precision FLOAT,
            ADD COLUMN IF NOT EXISTS test_recall FLOAT,
            ADD COLUMN IF NOT EXISTS test_f1 FLOAT
    """)
    cur.execute("""
        ALTER TABLE training_epochs
            ADD COLUMN IF NOT EXISTS train_accuracy FLOAT,
            ADD COLUMN IF NOT EXISTS val_top5_accuracy FLOAT,
            ADD COLUMN IF NOT EXISTS val_precision FLOAT,
            ADD COLUMN IF NOT EXISTS val_recall FLOAT,
            ADD COLUMN IF NOT EXISTS val_f1 FLOAT,
            ADD COLUMN IF NOT EXISTS learning_rate FLOAT
    """)
    conn.commit()
    conn.close()


def _create_run(
    db_url, device, epochs, batch_size, lr, val_split, num_classes,
    test_split=0.15, image_size=DEFAULT_IMAGE_SIZE, augment=True,
    early_stopping_patience=5,
) -> int:
    _ensure_training_schema(db_url)
    conn = psycopg2.connect(db_url)
    cur  = conn.cursor()
    cur.execute("""
        INSERT INTO training_runs
            (device, epochs, batch_size, learning_rate,
             val_split, test_split, model_name, num_classes, image_size, augment,
             early_stopping_patience, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'running')
        RETURNING id
    """, (
        device, epochs, batch_size, lr, val_split, test_split, MODEL_NAME,
        num_classes, image_size, augment, early_stopping_patience,
    ))
    run_id = cur.fetchone()[0]
    conn.commit()
    conn.close()
    return run_id

def _save_epoch(db_url, run_id, epoch, metrics):
    conn = psycopg2.connect(db_url)
    cur  = conn.cursor()
    cur.execute("""
        INSERT INTO training_epochs (
            run_id, epoch, train_loss, train_accuracy, val_loss, val_accuracy,
            val_top5_accuracy, val_precision, val_recall, val_f1, learning_rate
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """, (
        run_id, epoch, metrics['train_loss'], metrics['train_accuracy'],
        metrics['val_loss'], metrics['val_accuracy'], metrics['val_top5_accuracy'],
        metrics['val_precision'], metrics['val_recall'], metrics['val_f1'],
        metrics['learning_rate'],
    ))
    conn.commit()
    conn.close()

def _finish_run(
    db_url, run_id, best_acc, best_epoch, model_path, mapping_path, charts_path,
    stopped_early, test_metrics,
):
    conn = psycopg2.connect(db_url)
    cur  = conn.cursor()
    cur.execute("""
        UPDATE training_runs SET
            finished_at       = NOW(),
            best_val_accuracy = %s,
            best_epoch        = %s,
            model_path        = %s,
            mapping_path      = %s,
            charts_path       = %s,
            stopped_early     = %s,
            test_loss         = %s,
            test_accuracy     = %s,
            test_top5_accuracy = %s,
            test_precision    = %s,
            test_recall       = %s,
            test_f1           = %s,
            status            = 'done'
        WHERE id = %s
    """, (
        best_acc, best_epoch, model_path, mapping_path, charts_path, stopped_early,
        test_metrics['loss'], test_metrics['accuracy'], test_metrics['top5_accuracy'],
        test_metrics['precision'], test_metrics['recall'], test_metrics['f1'],
        run_id,
    ))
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


def _classification_metrics(all_preds, all_labels, num_classes):
    if not all_labels:
        return 0.0, 0.0, 0.0

    precision_sum = recall_sum = f1_sum = 0.0
    active_classes = 0
    for cls in range(num_classes):
        tp = sum(1 for pred, label in zip(all_preds, all_labels) if pred == cls and label == cls)
        fp = sum(1 for pred, label in zip(all_preds, all_labels) if pred == cls and label != cls)
        fn = sum(1 for pred, label in zip(all_preds, all_labels) if pred != cls and label == cls)
        support = tp + fn
        if support == 0:
            continue
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / support
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0
        precision_sum += precision
        recall_sum += recall
        f1_sum += f1
        active_classes += 1

    if active_classes == 0:
        return 0.0, 0.0, 0.0
    return (
        precision_sum / active_classes,
        recall_sum / active_classes,
        f1_sum / active_classes,
    )


def _evaluate_model(model, loader, criterion, device, num_classes):
    model.eval()
    total_loss = correct = top5_correct = total = 0
    all_preds = []
    all_labels = []

    with torch.no_grad():
        for images, labels in loader:
            images, labels = images.to(device), labels.to(device)
            out = model(images)
            total_loss += criterion(out, labels).item()
            preds = out.max(1)[1]
            correct += preds.eq(labels).sum().item()
            if num_classes >= 5:
                top5 = out.topk(5, dim=1).indices
                top5_correct += top5.eq(labels.view(-1, 1)).sum().item()
            else:
                top5_correct += preds.eq(labels).sum().item()
            total += labels.size(0)
            all_preds.extend(preds.cpu().tolist())
            all_labels.extend(labels.cpu().tolist())

    precision, recall, f1 = _classification_metrics(all_preds, all_labels, num_classes)
    return {
        'loss': total_loss / len(loader) if len(loader) > 0 else 0.0,
        'accuracy': correct / total if total > 0 else 0.0,
        'top5_accuracy': top5_correct / total if total > 0 else 0.0,
        'precision': precision,
        'recall': recall,
        'f1': f1,
    }


def _save_charts(history, charts_path):
    if not history:
        return None
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    epochs = [m['epoch'] for m in history]
    fig, axes = plt.subplots(2, 2, figsize=(12, 8))

    axes[0, 0].plot(epochs, [m['train_loss'] for m in history], label='train')
    axes[0, 0].plot(epochs, [m['val_loss'] for m in history], label='val')
    axes[0, 0].set_title('Loss')
    axes[0, 0].legend()

    axes[0, 1].plot(epochs, [m['train_accuracy'] for m in history], label='train')
    axes[0, 1].plot(epochs, [m['val_accuracy'] for m in history], label='val')
    axes[0, 1].set_title('Accuracy')
    axes[0, 1].legend()

    axes[1, 0].plot(epochs, [m['val_precision'] for m in history], label='precision')
    axes[1, 0].plot(epochs, [m['val_recall'] for m in history], label='recall')
    axes[1, 0].plot(epochs, [m['val_f1'] for m in history], label='f1')
    axes[1, 0].set_title('Validation macro metrics')
    axes[1, 0].legend()

    axes[1, 1].plot(epochs, [m['learning_rate'] for m in history])
    axes[1, 1].set_title('Learning rate')

    for ax in axes.flat:
        ax.set_xlabel('Epoch')
        ax.grid(True, alpha=0.3)

    fig.tight_layout()
    fig.savefig(charts_path, dpi=150)
    plt.close(fig)
    return charts_path


# --- Головна функція тренування ---

async def run_training(
    run_id:     int,
    device_str: str,       # 'cpu' або 'cuda'
    epochs:     int,
    batch_size: int,
    lr:         float,
    val_split:  float,
    test_split: float = 0.15,
    image_size: int = DEFAULT_IMAGE_SIZE,
    augment: bool = True,
    early_stopping_patience: int = 5,
    early_stopping_min_delta: float = 0.0,
):
    settings = get_settings()
    db_url   = settings.db_url

    try:
        device = torch.device(device_str)
        logger.info(f'[run {run_id}] Starting on {device}')

        _ensure_training_schema(db_url)
        train_transform, val_transform = build_transforms(image_size=image_size, augment=augment)

        # Dataset
        full_ds  = BirdDataset(db_url, settings.photos_dir)
        val_size = int(len(full_ds) * val_split)
        test_size = int(len(full_ds) * test_split)
        train_size = len(full_ds) - val_size - test_size
        if train_size <= 0 or val_size <= 0 or test_size <= 0:
            raise ValueError('Недостатньо фото для train/validation/test split')

        train_base, val_base, test_base = random_split(
            full_ds, [train_size, val_size, test_size]
        )
        train_ds = TransformedSubset(train_base, train_transform)
        val_ds = TransformedSubset(val_base, val_transform)
        test_ds = TransformedSubset(test_base, val_transform)

        # num_workers=0 для CPU щоб не було overhead на малих датасетах
        nw = 0 if device_str == 'cpu' else 4
        train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True,  num_workers=nw)
        val_loader   = DataLoader(val_ds,   batch_size=batch_size, shuffle=False, num_workers=nw)
        test_loader  = DataLoader(test_ds,  batch_size=batch_size, shuffle=False, num_workers=nw)

        # Модель
        model = timm.create_model(
            MODEL_NAME, pretrained=True, num_classes=full_ds.num_classes
        ).to(device)

        # Шляхи збереження
        os.makedirs(settings.models_dir, exist_ok=True)
        ts           = datetime.now().strftime('%Y%m%d_%H%M%S')
        model_path   = os.path.join(settings.models_dir, f'model_{ts}.pth')
        mapping_path = os.path.join(settings.models_dir, f'mapping_{ts}.pth')
        charts_path  = os.path.join(settings.models_dir, f'charts_{ts}.png')
        torch.save(full_ds.idx_to_species, mapping_path)

        optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)
        criterion = nn.CrossEntropyLoss()

        best_val_acc = -1.0
        best_epoch   = 0
        epochs_without_improvement = 0
        stopped_early = False
        history = []

        for epoch in range(1, epochs + 1):
            current_lr = optimizer.param_groups[0]['lr']

            # Train
            model.train()
            train_loss = 0.0
            train_correct = train_total = 0
            for images, labels in train_loader:
                images, labels = images.to(device), labels.to(device)
                optimizer.zero_grad()
                logits = model(images)
                loss = criterion(logits, labels)
                loss.backward()
                optimizer.step()
                train_loss += loss.item()
                train_correct += logits.max(1)[1].eq(labels).sum().item()
                train_total += labels.size(0)

            scheduler.step()

            train_acc  = train_correct / train_total if train_total > 0 else 0.0
            t_loss_avg = train_loss / len(train_loader) if len(train_loader) > 0 else 0.0
            val_metrics = _evaluate_model(model, val_loader, criterion, device, full_ds.num_classes)

            epoch_metrics = {
                'epoch': epoch,
                'train_loss': t_loss_avg,
                'train_accuracy': train_acc,
                'val_loss': val_metrics['loss'],
                'val_accuracy': val_metrics['accuracy'],
                'val_top5_accuracy': val_metrics['top5_accuracy'],
                'val_precision': val_metrics['precision'],
                'val_recall': val_metrics['recall'],
                'val_f1': val_metrics['f1'],
                'learning_rate': current_lr,
            }
            history.append(epoch_metrics)

            logger.info(
                f'[run {run_id}] Epoch {epoch}/{epochs} '
                f'train_loss={t_loss_avg:.4f} train_acc={train_acc:.4f} '
                f'val_loss={val_metrics["loss"]:.4f} val_acc={val_metrics["accuracy"]:.4f} '
                f'val_f1={val_metrics["f1"]:.4f}'
            )

            # Зберігаємо метрики епохи в БД
            _save_epoch(db_url, run_id, epoch, epoch_metrics)

            # Зберігаємо модель тільки якщо покращилась
            if val_metrics['accuracy'] > best_val_acc + early_stopping_min_delta:
                best_val_acc = val_metrics['accuracy']
                best_epoch   = epoch
                epochs_without_improvement = 0
                torch.save(model.state_dict(), model_path)
                logger.info(f'[run {run_id}] New best model saved (acc={best_val_acc:.4f})')
            else:
                epochs_without_improvement += 1
                if (
                    early_stopping_patience > 0
                    and epochs_without_improvement >= early_stopping_patience
                ):
                    stopped_early = True
                    logger.info(
                        f'[run {run_id}] Early stopping at epoch {epoch}. '
                        f'Best epoch={best_epoch}, best_acc={best_val_acc:.4f}'
                    )
                    break

        _save_charts(history, charts_path)
        model.load_state_dict(torch.load(model_path, map_location=device))
        test_metrics = _evaluate_model(model, test_loader, criterion, device, full_ds.num_classes)
        logger.info(
            f'[run {run_id}] Test metrics: loss={test_metrics["loss"]:.4f} '
            f'acc={test_metrics["accuracy"]:.4f} f1={test_metrics["f1"]:.4f}'
        )
        _finish_run(
            db_url, run_id, best_val_acc, best_epoch, model_path, mapping_path,
            charts_path, stopped_early, test_metrics,
        )
        logger.info(f'[run {run_id}] Done. Best acc={best_val_acc:.4f} (epoch {best_epoch})')

    except Exception as e:
        logger.exception(f'[run {run_id}] Training failed: {e}')
        _fail_run(db_url, run_id, str(e))
        raise
