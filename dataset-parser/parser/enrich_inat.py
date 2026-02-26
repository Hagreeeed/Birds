"""
Допарсинг мета-інформації з iNaturalist API.

Для кожного виду в таблиці species:
1. Знаходить taxon_id через пошук по латинській назві
2. Отримує українську назву (locale=uk)
3. Витягує таксономію (order, family) з ancestors
4. Отримує conservation_status (IUCN)
"""

import sys
import time
import logging

import requests
import psycopg2
from urllib.parse import urlparse

import config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("enrich_inat")

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "BirdDatasetParser/1.0 (educational project)",
    "Accept": "application/json",
})

API_BASE = config.INATURALIST_API_BASE


def get_connection():
    parsed = urlparse(config.DB_URL)
    conn = psycopg2.connect(
        host=parsed.hostname,
        port=parsed.port or 5432,
        dbname=parsed.path.lstrip("/"),
        user=parsed.username,
        password=parsed.password,
    )
    conn.autocommit = False
    return conn


def find_taxon(species_name: str) -> dict | None:
    """Знайти таксон по латинській назві."""
    url = f"{API_BASE}/taxa"
    params = {
        "q": species_name,
        "locale": "uk",
        "rank": "species",
        "per_page": 5,
    }

    time.sleep(config.REQUEST_DELAY)
    try:
        resp = SESSION.get(url, params=params, timeout=30)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        logger.warning("Помилка пошуку таксона %s: %s", species_name, e)
        return None

    results = data.get("results", [])
    # Шукаємо точний збіг по назві
    for taxon in results:
        if taxon.get("name", "").lower() == species_name.lower():
            return taxon

    # Якщо точного збігу немає — беремо перший результат
    if results:
        return results[0]

    return None


def get_taxon_details(taxon_id: int) -> dict | None:
    """Отримати детальну інфу по taxon_id з locale=uk."""
    url = f"{API_BASE}/taxa/{taxon_id}"
    params = {"locale": "uk"}

    time.sleep(config.REQUEST_DELAY)
    try:
        resp = SESSION.get(url, params=params, timeout=30)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        logger.warning("Помилка отримання таксона %d: %s", taxon_id, e)
        return None

    results = data.get("results", [])
    return results[0] if results else None


def extract_meta(taxon_data: dict) -> dict:
    """Витягнути мета-інформацію з відповіді API."""
    meta = {
        "taxon_id": taxon_data.get("id"),
        "common_name_ua": taxon_data.get("preferred_common_name"),
        "order_name": None,
        "order_name_ua": None,
        "family_name": None,
        "family_name_ua": None,
        "conservation_status": None,
    }

    # Таксономія з ancestors
    ancestors = taxon_data.get("ancestors", [])
    for ancestor in ancestors:
        rank = ancestor.get("rank")
        if rank == "order":
            meta["order_name"] = ancestor.get("name")
            meta["order_name_ua"] = ancestor.get("preferred_common_name")
        elif rank == "family":
            meta["family_name"] = ancestor.get("name")
            meta["family_name_ua"] = ancestor.get("preferred_common_name")

    # Охоронний статус
    cs = taxon_data.get("conservation_status")
    if cs:
        meta["conservation_status"] = cs.get("status")
    else:
        # Спробувати з conservation_statuses
        statuses = taxon_data.get("conservation_statuses", [])
        for s in statuses:
            if s.get("authority") == "IUCN Red List":
                meta["conservation_status"] = s.get("status")
                break

    return meta


def update_species_meta(conn, species_id: int, meta: dict):
    """Оновити мета-інформацію виду в БД."""
    with conn.cursor() as cur:
        cur.execute("""
            UPDATE species SET
                taxon_id = %s,
                common_name_ua = %s,
                order_name = %s,
                order_name_ua = %s,
                family_name = %s,
                family_name_ua = %s,
                conservation_status = %s,
                meta_updated_at = NOW()
            WHERE id = %s
        """, (
            meta["taxon_id"],
            meta["common_name_ua"],
            meta["order_name"],
            meta["order_name_ua"],
            meta["family_name"],
            meta["family_name_ua"],
            meta["conservation_status"],
            species_id,
        ))
    conn.commit()


def main():
    logger.info("=" * 60)
    logger.info("🦅 Допарсинг мета-інформації з iNaturalist")
    logger.info("=" * 60)

    conn = get_connection()

    # Отримати всі види без taxon_id (ще не оброблені)
    with conn.cursor() as cur:
        cur.execute("""
            SELECT id, name FROM species
            WHERE taxon_id IS NULL
            ORDER BY id
        """)
        species_list = cur.fetchall()

    total = len(species_list)
    if total == 0:
        logger.info("Всі види вже збагачені з iNaturalist!")
        return

    logger.info("Потрібно обробити %d видів", total)

    success = 0
    failed = 0
    failed_species = []

    for idx, (species_id, species_name) in enumerate(species_list, 1):
        logger.info("[%d/%d] %s", idx, total, species_name)

        # Крок 1: знайти taxon
        taxon = find_taxon(species_name)
        if not taxon:
            logger.warning("  ✗ Таксон не знайдено")
            failed += 1
            failed_species.append(species_name)
            continue

        taxon_id = taxon["id"]

        # Крок 2: отримати деталі з locale=uk
        details = get_taxon_details(taxon_id)
        if not details:
            logger.warning("  ✗ Деталі не отримано для taxon_id=%d", taxon_id)
            failed += 1
            failed_species.append(species_name)
            continue

        # Крок 3: витягнути мета-інфу
        meta = extract_meta(details)

        # Крок 4: зберегти в БД
        update_species_meta(conn, species_id, meta)

        ua_name = meta.get("common_name_ua") or "—"
        logger.info("  ✓ %s | %s | %s",
                     ua_name, meta.get("family_name", "—"),
                     meta.get("conservation_status", "—"))
        success += 1

    logger.info("")
    logger.info("=" * 60)
    logger.info("📊 Результати:")
    logger.info("  Успішно:  %d/%d", success, total)
    logger.info("  Помилок:  %d", failed)
    if failed_species:
        logger.info("  Не знайдені:")
        for name in failed_species:
            logger.info("    - %s", name)
    logger.info("=" * 60)

    conn.close()


if __name__ == "__main__":
    main()
