"""
Допарсинг з Вікіпедії (українська версія).

Для кожного виду з common_name_ua:
1. Шукає статтю по українській назві
2. Витягує опис (перший абзац)
3. Парсить з тексту: habitat, size_category, migratory
"""

import re
import sys
import time
import logging
import html

import requests
import psycopg2
from urllib.parse import urlparse, quote

import config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("enrich_wiki")

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "BirdDatasetParser/1.0 (educational project)",
})

WIKI_API = "https://uk.wikipedia.org/w/api.php"
WIKI_REST = "https://uk.wikipedia.org/api/rest_v1"


def search_wiki(query: str) -> str | None:
    """Пошук статті у Вікіпедії. Повертає назву сторінки."""
    params = {
        "action": "query",
        "list": "search",
        "srsearch": query,
        "format": "json",
        "utf8": 1,
        "srlimit": 3,
    }
    time.sleep(0.5)
    try:
        resp = SESSION.get(WIKI_API, params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        logger.warning("Wiki search error for '%s': %s", query, e)
        return None

    results = data.get("query", {}).get("search", [])
    if not results:
        return None

    return results[0].get("title")


def get_wiki_extract(title: str) -> str | None:
    """Отримати текст статті (intro) з Вікіпедії."""
    params = {
        "action": "query",
        "titles": title,
        "prop": "extracts",
        "exintro": True,
        "explaintext": True,
        "format": "json",
        "utf8": 1,
    }
    time.sleep(0.5)
    try:
        resp = SESSION.get(WIKI_API, params=params, timeout=15)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        logger.warning("Wiki extract error for '%s': %s", title, e)
        return None

    pages = data.get("query", {}).get("pages", {})
    for page_id, page in pages.items():
        if page_id == "-1":
            return None
        extract = page.get("extract", "")
        if extract:
            return extract.strip()

    return None


def parse_size_category(text: str) -> str | None:
    """Визначити розмірну категорію з тексту."""
    # Шукаємо довжину тіла в см
    patterns = [
        r'довжин[аою]\s+тіла?\s+(\d+)[–\-](\d+)\s*см',
        r'довжин[аою]\s+(\d+)[–\-](\d+)\s*см',
        r'розмір[иом]?\s+(\d+)[–\-](\d+)\s*см',
        r'(\d+)[–\-](\d+)\s*см\s+(?:довжин|завдовжки)',
    ]
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            avg_cm = (int(match.group(1)) + int(match.group(2))) / 2
            if avg_cm < 20:
                return "малий"
            elif avg_cm < 40:
                return "середній"
            else:
                return "великий"
    return None


def parse_migratory(text: str) -> bool | None:
    """Визначити чи вид перелітний."""
    text_lower = text.lower()
    migratory_words = ['перелітний', 'перелітна', 'перелітні',
                       'зимує в африці', 'відлітає на зиму',
                       'мігрує', 'мігруючий']
    resident_words = ['осілий', 'осіла', 'осілі',
                      'не відлітає', 'зимує в україні',
                      'зимуючий', 'зимуючі', 'зимує на місці']

    if any(w in text_lower for w in migratory_words):
        return True
    if any(w in text_lower for w in resident_words):
        return False
    return None


def parse_habitat(text: str) -> str | None:
    """Визначити середовище існування."""
    text_lower = text.lower()
    habitats = []

    if any(w in text_lower for w in ['ліс', 'лісов', 'деревн', 'гай', 'діброва']):
        habitats.append('ліс')
    if any(w in text_lower for w in ['поле', 'степ', 'луг', 'лук', 'пасовищ']):
        habitats.append('поле')
    if any(w in text_lower for w in ['водойм', 'річк', 'озер', 'болот', 'ставк', 'берег']):
        habitats.append('водойма')
    if any(w in text_lower for w in ['місто', 'селищ', 'парк', 'сад', 'населен']):
        habitats.append('місто')
    if any(w in text_lower for w in ['гір', 'скел', 'альпійськ']):
        habitats.append('гори')

    return ', '.join(habitats) if habitats else None


def update_species_wiki(conn, species_id: int, data: dict):
    """Оновити wiki-інформацію виду в БД."""
    with conn.cursor() as cur:
        cur.execute("""
            UPDATE species SET
                description_ua = %s,
                habitat_ua = %s,
                size_category = %s,
                migratory = %s,
                wiki_url = %s,
                meta_updated_at = NOW()
            WHERE id = %s
        """, (
            data.get("description_ua"),
            data.get("habitat_ua"),
            data.get("size_category"),
            data.get("migratory"),
            data.get("wiki_url"),
            species_id,
        ))
    conn.commit()


def main():
    logger.info("=" * 60)
    logger.info("📖 Допарсинг з Вікіпедії (українська)")
    logger.info("=" * 60)

    parsed = urlparse(config.DB_URL)
    conn = psycopg2.connect(
        host=parsed.hostname,
        port=parsed.port or 5432,
        dbname=parsed.path.lstrip("/"),
        user=parsed.username,
        password=parsed.password,
    )
    conn.autocommit = False

    # Отримати види з common_name_ua (вже оброблені iNaturalist)
    # але без wiki_url (ще не оброблені Вікіпедією)
    with conn.cursor() as cur:
        cur.execute("""
            SELECT id, name, common_name_ua FROM species
            WHERE common_name_ua IS NOT NULL
              AND wiki_url IS NULL
            ORDER BY id
        """)
        species_list = cur.fetchall()

    total = len(species_list)
    if total == 0:
        logger.info("Всі види вже збагачені з Вікіпедії!")
        return

    logger.info("Потрібно обробити %d видів", total)

    success = 0
    failed = 0

    for idx, (species_id, latin_name, ua_name) in enumerate(species_list, 1):
        logger.info("[%d/%d] %s (%s)", idx, total, ua_name, latin_name)

        # Спробувати знайти по українській назві
        wiki_title = search_wiki(ua_name)

        # Якщо не знайшли — спробувати латинську
        if not wiki_title:
            wiki_title = search_wiki(latin_name)

        if not wiki_title:
            logger.warning("  ✗ Статтю не знайдено")
            failed += 1
            continue

        # Отримати текст
        extract = get_wiki_extract(wiki_title)
        if not extract:
            logger.warning("  ✗ Текст статті порожній")
            failed += 1
            continue

        # Перевірка релевантності — чи згадується назва птаха
        extract_lower = extract.lower()
        is_relevant = (
            ua_name.lower() in extract_lower or
            latin_name.lower() in extract_lower or
            "птах" in extract_lower or
            "пташ" in extract_lower
        )

        if not is_relevant:
            logger.warning("  ✗ Стаття не про цього птаха: %s", wiki_title)
            failed += 1
            continue

        # Парсинг мета-інфо з тексту
        description = extract.split('\n')[0][:500]  # Перший абзац, до 500 символів

        data = {
            "description_ua": description,
            "habitat_ua": parse_habitat(extract),
            "size_category": parse_size_category(extract),
            "migratory": parse_migratory(extract),
            "wiki_url": f"https://uk.wikipedia.org/wiki/{quote(wiki_title)}",
        }

        update_species_wiki(conn, species_id, data)

        info_parts = []
        if data["habitat_ua"]:
            info_parts.append(f"🏠 {data['habitat_ua']}")
        if data["size_category"]:
            info_parts.append(f"📏 {data['size_category']}")
        if data["migratory"] is not None:
            info_parts.append("✈️ перелітний" if data["migratory"] else "🏡 осілий")

        logger.info("  ✓ %s", " | ".join(info_parts) if info_parts else "опис знайдено")
        success += 1

    logger.info("")
    logger.info("=" * 60)
    logger.info("📊 Результати:")
    logger.info("  Успішно:  %d/%d", success, total)
    logger.info("  Не знайдено: %d", failed)
    logger.info("=" * 60)

    conn.close()


if __name__ == "__main__":
    main()
