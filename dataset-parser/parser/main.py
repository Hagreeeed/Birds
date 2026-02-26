"""
Bird Dataset Parser — головний скрипт.

Пайплайн:
1. Підключення до БД
2. Отримати список видів птахів України з iNaturalist
3. Для кожного виду — отримати спостереження і фото
4. Скачати всі pending фото
5. Оновити статистику
6. Деактивувати рідкісні види
"""

import sys
import logging

import config
import db
import inaturalist
import downloader

# ── Logging ───────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("parser")


def main():
    logger.info("=" * 60)
    logger.info("🦅 Bird Dataset Parser — Старт")
    logger.info("=" * 60)
    logger.info("PHOTOS_DIR: %s", config.PHOTOS_DIR)
    logger.info("PHOTOS_PER_SPECIES: %d", config.PHOTOS_PER_SPECIES)
    logger.info("PLACE_ID: %d (Україна)", config.PLACE_ID)
    logger.info("TAXON_ID: %d (Aves)", config.TAXON_ID)
    logger.info("")

    # 1. Підключення до БД
    logger.info("Підключення до БД...")
    conn = db.get_connection()

    # 2. Отримати список видів
    logger.info("Отримуємо список видів птахів України...")
    species_list = inaturalist.fetch_species_list(limit=config.MAX_SPECIES)
    logger.info("Знайдено %d видів", len(species_list))

    # 3. Зберегти види в БД
    for sp in species_list:
        db.upsert_species(conn, sp["name"], sp.get("common_name"))

    # 4. Для кожного виду — отримати спостереження та фото
    total_species = len(species_list)
    for idx, sp in enumerate(species_list, 1):
        species_name = sp["name"]
        taxon_id = sp["taxon_id"]

        # Перевірити скільки фото вже є
        existing_count = db.get_species_photo_count(conn, species_name)
        needed = config.PHOTOS_PER_SPECIES - existing_count

        if needed <= 0:
            logger.info("[%d/%d] %s — вже %d фото, пропускаємо",
                        idx, total_species, species_name, existing_count)
            continue

        logger.info("[%d/%d] %s — є %d фото, потрібно ще %d",
                    idx, total_species, species_name, existing_count, needed)

        # Отримати спостереження з API
        try:
            observations = inaturalist.fetch_observations(taxon_id, max_photos=needed)
        except Exception as e:
            logger.error("Помилка при отримані спостережень для %s: %s",
                         species_name, e)
            continue

        # Зберегти в БД
        obs_count = 0
        photo_count = 0
        for obs in observations:
            db.insert_observation(conn, obs)
            obs_count += 1

            photos = obs.get("photos", [])
            if photos:
                db.insert_photos_batch(conn, photos)
                photo_count += len(photos)

        logger.info("  → Збережено %d спостережень, %d фото", obs_count, photo_count)

    # 5. Скачати всі pending фото
    logger.info("")
    logger.info("=" * 60)
    logger.info("Починаємо завантаження фото...")
    logger.info("=" * 60)
    downloader.process_pending_photos(conn)

    # 6. Оновити статистику
    logger.info("Оновлюємо статистику видів...")
    db.update_species_photo_counts(conn)

    # 7. Деактивувати рідкісні види
    deactivated = db.deactivate_rare_species(conn, config.MIN_PHOTOS_FOR_ACTIVE)
    logger.info("Деактивовано %d видів з < %d фото",
                deactivated, config.MIN_PHOTOS_FOR_ACTIVE)

    # 8. Фінальна статистика
    stats = db.get_stats(conn)
    logger.info("")
    logger.info("=" * 60)
    logger.info("📊 Фінальна статистика:")
    logger.info("  Всього видів:        %d", stats["total_species"])
    logger.info("  Активних видів:      %d", stats["active_species"])
    logger.info("  Спостережень:        %d", stats["total_observations"])
    logger.info("  Всього фото:         %d", stats["total_photos"])
    logger.info("  Завантажено фото:    %d", stats["downloaded_photos"])
    logger.info("=" * 60)
    logger.info("✅ Готово!")

    conn.close()


if __name__ == "__main__":
    main()
