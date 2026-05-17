import asyncio
from app.db.connection import get_conn, release_conn
from app.core.config import get_settings
import logging
import psycopg2

logger = logging.getLogger(__name__)

# Зберігаємо asyncio.Task щоб можна було перевірити чи живий
_active_tasks: dict[int, asyncio.Task] = {}

def _ensure_training_schema():
    settings = get_settings()
    conn = psycopg2.connect(settings.db_url)
    cur = conn.cursor()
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

def register_task(run_id: int, task: asyncio.Task):
    _active_tasks[run_id] = task

def is_running(run_id: int) -> bool:
    task = _active_tasks.get(run_id)
    return task is not None and not task.done()

def get_run_status(run_id: int) -> dict | None:
    _ensure_training_schema()
    conn = get_conn()
    try:
        cur = conn.cursor()

        # Основна інфо про запуск
        cur.execute("""
            SELECT id, status, device, epochs, best_val_accuracy,
                   best_epoch, model_path, charts_path, stopped_early,
                   test_loss, test_accuracy, test_top5_accuracy,
                   test_precision, test_recall, test_f1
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
            'charts_path':        row[7],
            'stopped_early':      bool(row[8]),
            'test_loss':          row[9],
            'test_accuracy':      row[10],
            'test_top5_accuracy': row[11],
            'test_precision':     row[12],
            'test_recall':        row[13],
            'test_f1':            row[14],
            'current_epoch':      None,
            'epochs_history':     [],
        }

        # Метрики по епохах
        cur.execute("""
            SELECT epoch, train_loss, train_accuracy, val_loss, val_accuracy,
                   val_top5_accuracy, val_precision, val_recall, val_f1, learning_rate
            FROM training_epochs
            WHERE run_id = %s
            ORDER BY epoch
        """, (run_id,))
        history = cur.fetchall()
        run['epochs_history'] = [
            {
                'epoch': r[0],
                'train_loss': r[1],
                'train_accuracy': r[2],
                'val_loss': r[3],
                'val_accuracy': r[4],
                'val_top5_accuracy': r[5],
                'val_precision': r[6],
                'val_recall': r[7],
                'val_f1': r[8],
                'learning_rate': r[9],
            }
            for r in history
        ]
        if history:
            run['current_epoch'] = history[-1][0]

        return run
    finally:
        release_conn(conn)

def get_all_runs() -> list[dict]:
    _ensure_training_schema()
    conn = get_conn()
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT id, status, device, epochs, best_val_accuracy,
                   best_epoch, model_path, charts_path, stopped_early,
                   test_accuracy, test_f1, started_at, finished_at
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
                'charts_path':       r[7],
                'stopped_early':     bool(r[8]),
                'test_accuracy':     r[9],
                'test_f1':           r[10],
                'started_at':        str(r[11]),
                'finished_at':       str(r[12]) if r[12] else None,
            }
            for r in rows
        ]
    finally:
        release_conn(conn)
