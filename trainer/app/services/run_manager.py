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
