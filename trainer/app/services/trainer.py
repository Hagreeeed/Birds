import os
import random
import csv
import torch
import torch.nn as nn
import timm
from torch.utils.data import DataLoader, Subset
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
    def __init__(self, db_url: str, photos_dir: str, transform=None, sample_fraction: float = 1.0):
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
            ORDER BY s.id, p.id
        """)
        rows = cur.fetchall()
        conn.close()

        if sample_fraction < 1.0:
            rng = random.Random(42)
            by_species = {}
            for row in rows:
                by_species.setdefault(row[1], []).append(row)
            sampled_rows = []
            for species_rows in by_species.values():
                keep_count = max(1, int(len(species_rows) * sample_fraction))
                sampled_rows.extend(rng.sample(species_rows, keep_count))
            rows = sorted(sampled_rows, key=lambda row: (row[1], row[0]))

        species_ids         = sorted(set(r[1] for r in rows))
        self.class_to_idx   = {sid: idx for idx, sid in enumerate(species_ids)}
        self.idx_to_species = {idx: sid for sid, idx in self.class_to_idx.items()}
        self.samples = []
        skipped_missing = 0
        for row in rows:
            path = os.path.join(photos_dir, row[0])
            if not os.path.exists(path):
                skipped_missing += 1
                continue
            self.samples.append((path, self.class_to_idx[row[1]]))

        if skipped_missing:
            logger.warning('Skipped %s DB photo rows with missing local files', skipped_missing)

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


class EvaluationSubset(Dataset):
    def __init__(self, subset: Subset, transform):
        self.subset = subset
        self.transform = transform

    def __len__(self): return len(self.subset)

    def __getitem__(self, i):
        path, label = self.subset.dataset.samples[self.subset.indices[i]]
        img = Image.open(path).convert('RGB')
        return self.transform(img), label, path


def _stratified_split(dataset: BirdDataset, val_split: float, test_split: float, seed: int = 42):
    rng = random.Random(seed)
    by_class = {}
    for idx, (_, label) in enumerate(dataset.samples):
        by_class.setdefault(label, []).append(idx)

    train_indices = []
    val_indices = []
    test_indices = []
    for label, indices in by_class.items():
        rng.shuffle(indices)
        n = len(indices)
        val_count = max(1, int(n * val_split))
        test_count = max(1, int(n * test_split))
        if val_count + test_count >= n:
            raise ValueError(f'Not enough photos for stratified split in class {label}: {n}')

        val_indices.extend(indices[:val_count])
        test_indices.extend(indices[val_count:val_count + test_count])
        train_indices.extend(indices[val_count + test_count:])

    rng.shuffle(train_indices)
    rng.shuffle(val_indices)
    rng.shuffle(test_indices)
    return (
        Subset(dataset, train_indices),
        Subset(dataset, val_indices),
        Subset(dataset, test_indices),
    )


# --- DB helpers ---

def _ensure_training_schema(db_url):
    conn = psycopg2.connect(db_url)
    cur  = conn.cursor()
    cur.execute("""
        ALTER TABLE training_runs
            ADD COLUMN IF NOT EXISTS test_split FLOAT,
            ADD COLUMN IF NOT EXISTS image_size INT,
            ADD COLUMN IF NOT EXISTS augment BOOLEAN,
            ADD COLUMN IF NOT EXISTS sample_fraction FLOAT,
            ADD COLUMN IF NOT EXISTS early_stopping_patience INT,
            ADD COLUMN IF NOT EXISTS stopped_early BOOLEAN DEFAULT FALSE,
            ADD COLUMN IF NOT EXISTS charts_path TEXT,
            ADD COLUMN IF NOT EXISTS confusion_path TEXT,
            ADD COLUMN IF NOT EXISTS per_class_metrics_path TEXT,
            ADD COLUMN IF NOT EXISTS predictions_path TEXT,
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
    sample_fraction=1.0, early_stopping_patience=5,
) -> int:
    _ensure_training_schema(db_url)
    conn = psycopg2.connect(db_url)
    cur  = conn.cursor()
    cur.execute("""
        INSERT INTO training_runs
            (device, epochs, batch_size, learning_rate,
             val_split, test_split, model_name, num_classes, image_size, augment,
             sample_fraction, early_stopping_patience, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'running')
        RETURNING id
    """, (
        device, epochs, batch_size, lr, val_split, test_split, MODEL_NAME,
        num_classes, image_size, augment, sample_fraction, early_stopping_patience,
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
    stopped_early, test_metrics, eval_artifacts=None,
):
    eval_artifacts = eval_artifacts or {}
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
            confusion_path    = %s,
            per_class_metrics_path = %s,
            predictions_path  = %s,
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
        best_acc, best_epoch, model_path, mapping_path, charts_path,
        eval_artifacts.get('confusion_path'),
        eval_artifacts.get('per_class_metrics_path'),
        eval_artifacts.get('predictions_path'),
        stopped_early,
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


def _species_lookup(db_url):
    conn = psycopg2.connect(db_url)
    cur = conn.cursor()
    cur.execute("SELECT id, name, common_name, common_name_ua FROM species")
    lookup = {
        row[0]: {
            'name': row[1],
            'common_name': row[2],
            'common_name_ua': row[3],
        }
        for row in cur.fetchall()
    }
    conn.close()
    return lookup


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


def _save_detailed_evaluation(
    model, loader, criterion, device, dataset, db_url,
    confusion_path, per_class_path, predictions_path, top_k=5,
):
    model.eval()
    species_lookup = _species_lookup(db_url)
    k = min(top_k, dataset.num_classes)
    confusion = [[0 for _ in range(dataset.num_classes)] for _ in range(dataset.num_classes)]
    class_stats = [
        {'support': 0, 'tp': 0, 'predicted': 0}
        for _ in range(dataset.num_classes)
    ]
    total_loss = correct = topk_correct = total = 0
    prediction_rows = []

    with torch.no_grad():
        for images, labels, paths in loader:
            images, labels = images.to(device), labels.to(device)
            out = model(images)
            probs = torch.softmax(out, dim=1)
            total_loss += criterion(out, labels).item()
            preds = out.max(1)[1]
            top_probs, top_indices = probs.topk(k, dim=1)

            correct += preds.eq(labels).sum().item()
            topk_correct += top_indices.eq(labels.view(-1, 1)).sum().item()
            total += labels.size(0)

            for i in range(labels.size(0)):
                true_idx = int(labels[i].item())
                pred_idx = int(preds[i].item())
                confidence = float(probs[i, pred_idx].item())
                true_species_id = dataset.idx_to_species[true_idx]
                pred_species_id = dataset.idx_to_species[pred_idx]

                confusion[true_idx][pred_idx] += 1
                class_stats[true_idx]['support'] += 1
                class_stats[pred_idx]['predicted'] += 1
                if true_idx == pred_idx:
                    class_stats[true_idx]['tp'] += 1

                top_items = []
                for rank, (prob, class_idx) in enumerate(
                    zip(top_probs[i].cpu().tolist(), top_indices[i].cpu().tolist()),
                    start=1,
                ):
                    species_id = dataset.idx_to_species[int(class_idx)]
                    info = species_lookup.get(species_id, {})
                    top_items.append(
                        f"{rank}:{species_id}:{info.get('name', '')}:{prob:.6f}"
                    )

                true_info = species_lookup.get(true_species_id, {})
                pred_info = species_lookup.get(pred_species_id, {})
                prediction_rows.append({
                    'path': paths[i],
                    'true_class_idx': true_idx,
                    'true_species_id': true_species_id,
                    'true_name': true_info.get('name', ''),
                    'true_common_name': true_info.get('common_name', ''),
                    'true_common_name_ua': true_info.get('common_name_ua', ''),
                    'pred_class_idx': pred_idx,
                    'pred_species_id': pred_species_id,
                    'pred_name': pred_info.get('name', ''),
                    'pred_common_name': pred_info.get('common_name', ''),
                    'pred_common_name_ua': pred_info.get('common_name_ua', ''),
                    'confidence': confidence,
                    'correct': true_idx == pred_idx,
                    'true_in_top_k': true_idx in [int(x) for x in top_indices[i].cpu().tolist()],
                    'top_k': '|'.join(top_items),
                })

    with open(confusion_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['true_class_idx', 'true_species_id', 'pred_class_idx', 'pred_species_id', 'count'])
        for true_idx, row in enumerate(confusion):
            for pred_idx, count in enumerate(row):
                if count:
                    writer.writerow([
                        true_idx, dataset.idx_to_species[true_idx],
                        pred_idx, dataset.idx_to_species[pred_idx],
                        count,
                    ])

    with open(per_class_path, 'w', newline='', encoding='utf-8') as f:
        fieldnames = [
            'class_idx', 'species_id', 'name', 'common_name', 'common_name_ua',
            'support', 'predicted', 'tp', 'precision', 'recall', 'f1',
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for class_idx, stats in enumerate(class_stats):
            species_id = dataset.idx_to_species[class_idx]
            info = species_lookup.get(species_id, {})
            precision = stats['tp'] / stats['predicted'] if stats['predicted'] else 0.0
            recall = stats['tp'] / stats['support'] if stats['support'] else 0.0
            f1 = (
                2 * precision * recall / (precision + recall)
                if (precision + recall) > 0 else 0.0
            )
            writer.writerow({
                'class_idx': class_idx,
                'species_id': species_id,
                'name': info.get('name', ''),
                'common_name': info.get('common_name', ''),
                'common_name_ua': info.get('common_name_ua', ''),
                'support': stats['support'],
                'predicted': stats['predicted'],
                'tp': stats['tp'],
                'precision': precision,
                'recall': recall,
                'f1': f1,
            })

    with open(predictions_path, 'w', newline='', encoding='utf-8') as f:
        fieldnames = [
            'path', 'true_class_idx', 'true_species_id', 'true_name',
            'true_common_name', 'true_common_name_ua', 'pred_class_idx',
            'pred_species_id', 'pred_name', 'pred_common_name',
            'pred_common_name_ua', 'confidence', 'correct',
            'true_in_top_k', 'top_k',
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(prediction_rows)

    precision, recall, f1 = _classification_metrics(
        [row['pred_class_idx'] for row in prediction_rows],
        [row['true_class_idx'] for row in prediction_rows],
        dataset.num_classes,
    )
    return {
        'loss': total_loss / len(loader) if len(loader) > 0 else 0.0,
        'accuracy': correct / total if total > 0 else 0.0,
        'top5_accuracy': topk_correct / total if total > 0 else 0.0,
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
    sample_fraction: float = 1.0,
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
        full_ds  = BirdDataset(db_url, settings.photos_dir, sample_fraction=sample_fraction)
        train_base, val_base, test_base = _stratified_split(full_ds, val_split, test_split)
        train_ds = TransformedSubset(train_base, train_transform)
        val_ds = TransformedSubset(val_base, val_transform)
        test_ds = TransformedSubset(test_base, val_transform)
        eval_test_ds = EvaluationSubset(test_base, val_transform)

        # Keep workers disabled under Docker Desktop to avoid small /dev/shm bus errors.
        nw = 0
        train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True,  num_workers=nw)
        val_loader   = DataLoader(val_ds,   batch_size=batch_size, shuffle=False, num_workers=nw)
        test_loader  = DataLoader(test_ds,  batch_size=batch_size, shuffle=False, num_workers=nw)
        eval_test_loader = DataLoader(eval_test_ds, batch_size=batch_size, shuffle=False, num_workers=nw)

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
        confusion_path = os.path.join(settings.models_dir, f'confusion_{ts}.csv')
        per_class_path = os.path.join(settings.models_dir, f'per_class_{ts}.csv')
        predictions_path = os.path.join(settings.models_dir, f'predictions_{ts}.csv')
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
        test_metrics = _save_detailed_evaluation(
            model, eval_test_loader, criterion, device, full_ds, db_url,
            confusion_path, per_class_path, predictions_path,
        )
        logger.info(
            f'[run {run_id}] Test metrics: loss={test_metrics["loss"]:.4f} '
            f'acc={test_metrics["accuracy"]:.4f} f1={test_metrics["f1"]:.4f}'
        )
        _finish_run(
            db_url, run_id, best_val_acc, best_epoch, model_path, mapping_path,
            charts_path, stopped_early, test_metrics,
            {
                'confusion_path': confusion_path,
                'per_class_metrics_path': per_class_path,
                'predictions_path': predictions_path,
            },
        )
        logger.info(f'[run {run_id}] Done. Best acc={best_val_acc:.4f} (epoch {best_epoch})')

    except Exception as e:
        logger.exception(f'[run {run_id}] Training failed: {e}')
        _fail_run(db_url, run_id, str(e))
        raise
