"""
Допарсинг розширеного опису з Вікіпедії.

Для кожного виду з wiki_url — витягує повний текст інтро статті
і зберігає в fun_facts_ua.
"""

import sys
import time
import logging
import re

import requests
import psycopg2
from urllib.parse import urlparse, unquote

import config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("enrich_facts")

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "BirdDatasetParser/1.0 (educational project)",
})

WIKI_API = "https://uk.wikipedia.org/w/api.php"


def get_full_article(title: str) -> str | None:
    """Отримати повний текст статті (не тільки інтро)."""
    params = {
        "action": "query",
        "titles": title,
        "prop": "extracts",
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
        logger.warning("Wiki error for '%s': %s", title, e)
        return None

    pages = data.get("query", {}).get("pages", {})
    for page_id, page in pages.items():
        if page_id == "-1":
            return None
        return page.get("extract", "")

    return None


def extract_interesting_sections(text: str) -> str:
    """Витягнути цікаві секції зі статті."""
    if not text:
        return ""

    # Розбиваємо на секції по заголовках
    sections = re.split(r'\n== (.+?) ==\n', text)

    interesting_keywords = [
        'опис', 'зовнішн', 'поведін', 'спосіб життя', 'живлення',
        'харчування', 'їжа', 'розмноження', 'гніздування', 'гніздо',
        'поширення', 'ареал', 'середовище', 'цікав', 'особливост',
        'голос', 'спів', 'міграц', 'зимівл',
    ]

    result_parts = []

    # Завжди додаємо інтро (перша секція)
    intro = sections[0].strip()
    if intro:
        result_parts.append(intro)

    # Потім шукаємо цікаві секції
    i = 1
    while i < len(sections) - 1:
        section_title = sections[i].lower()
        section_text = sections[i + 1].strip()

        if any(kw in section_title for kw in interesting_keywords):
            # Прибираємо підзаголовки (=== ... ===)
            clean_text = re.sub(r'=+ .+? =+', '', section_text).strip()
            if clean_text and len(clean_text) > 30:
                result_parts.append(clean_text)

        i += 2

    result = '\n\n'.join(result_parts)

    # Обмежуємо до 2000 символів
    if len(result) > 2000:
        result = result[:1997] + '...'

    return result


def main():
    logger.info("=" * 60)
    logger.info("📖 Допарсинг розширеного опису з Вікіпедії")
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

    with conn.cursor() as cur:
        cur.execute("""
            SELECT id, name, common_name_ua, wiki_url FROM species
            WHERE wiki_url IS NOT NULL
              AND fun_facts_ua IS NULL
            ORDER BY id
        """)
        species_list = cur.fetchall()

    total = len(species_list)
    if total == 0:
        logger.info("Всі види вже мають розширений опис!")
        return

    logger.info("Потрібно обробити %d видів", total)

    success = 0
    failed = 0

    for idx, (species_id, latin_name, ua_name, wiki_url) in enumerate(species_list, 1):
        logger.info("[%d/%d] %s (%s)", idx, total, ua_name, latin_name)

        # Дістати назву сторінки з URL
        wiki_title = unquote(wiki_url.split("/wiki/")[-1]) if wiki_url else None
        if not wiki_title:
            failed += 1
            continue

        # Отримати повний текст
        full_text = get_full_article(wiki_title)
        if not full_text or len(full_text) < 50:
            logger.warning("  ✗ Текст занадто короткий або відсутній")
            failed += 1
            continue

        # Витягнути цікаві секції
        fun_facts = extract_interesting_sections(full_text)
        if not fun_facts or len(fun_facts) < 50:
            logger.warning("  ✗ Не вдалось витягнути цікаву інформацію")
            failed += 1
            continue

        # Зберегти
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE species SET fun_facts_ua = %s WHERE id = %s",
                (fun_facts, species_id),
            )
        conn.commit()

        logger.info("  ✓ %d символів", len(fun_facts))
        success += 1

    logger.info("")
    logger.info("=" * 60)
    logger.info("📊 Результати:")
    logger.info("  Успішно: %d/%d", success, total)
    logger.info("  Пропущено: %d", failed)
    logger.info("=" * 60)

    conn.close()


if __name__ == "__main__":
    main()
