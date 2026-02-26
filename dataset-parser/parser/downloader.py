import os
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from PIL import Image
from io import BytesIO

import config
import db

logger = logging.getLogger(__name__)

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "BirdDatasetParser/1.0 (educational project)",
})

# Кількість паралельних потоків для скачування
DOWNLOAD_WORKERS = 20


def download_photo(url: str, save_path: str) -> bool:
    """Скачати одне фото і зберегти на диск."""
    try:
        resp = SESSION.get(url, timeout=30)
        resp.raise_for_status()

        # Створити директорію якщо не існує
        os.makedirs(os.path.dirname(save_path), exist_ok=True)

        with open(save_path, "wb") as f:
            f.write(resp.content)

        return True
    except Exception as e:
        logger.warning("Не вдалось скачати %s: %s", url, e)
        return False


def sanitize_species_name(name: str) -> str:
    """Очистити назву виду для використання як назви папки."""
    return name.replace("/", "_").replace("\\", "_").strip()


def _download_single(photo: dict, photos_dir: str) -> tuple[int, str, bool]:
    """Скачати одне фото. Повертає (photo_id, save_path, success)."""
    species_dir = sanitize_species_name(photo["species_name"])
    save_path = os.path.join(photos_dir, species_dir, f"{photo['id']}.jpg")

    # Пропустити якщо файл вже існує на диску
    if os.path.exists(save_path):
        return (photo["id"], save_path, True)

    success = download_photo(photo["url"], save_path)
    return (photo["id"], save_path, success)


def process_pending_photos(conn, photos_dir: str | None = None):
    """Скачати всі pending фото з БД (паралельно)."""
    if photos_dir is None:
        photos_dir = config.PHOTOS_DIR

    pending = db.get_pending_photos(conn)
    total = len(pending)

    if total == 0:
        logger.info("Немає фото для завантаження")
        return

    logger.info("Починаємо завантаження %d фото (%d потоків)...", total, DOWNLOAD_WORKERS)
    downloaded = 0
    failed = 0

    with ThreadPoolExecutor(max_workers=DOWNLOAD_WORKERS) as executor:
        futures = {
            executor.submit(_download_single, photo, photos_dir): photo
            for photo in pending
        }

        for i, future in enumerate(as_completed(futures), 1):
            photo_id, save_path, success = future.result()

            if success:
                db.mark_photo_downloaded(conn, photo_id, save_path)
                downloaded += 1
            else:
                failed += 1

            if i % 500 == 0:
                logger.info("Прогрес: %d/%d (завантажено: %d, помилок: %d)",
                            i, total, downloaded, failed)

    logger.info(
        "Завантаження завершено: %d/%d (помилок: %d)",
        downloaded, total, failed,
    )
