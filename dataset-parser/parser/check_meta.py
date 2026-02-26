"""
Перевірка стану мета-інформації видів.
Показує скільки видів мають заповнені поля.
"""

import sys
import logging

import psycopg2
from urllib.parse import urlparse

import config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("check_meta")


def main():
    parsed = urlparse(config.DB_URL)
    conn = psycopg2.connect(
        host=parsed.hostname,
        port=parsed.port or 5432,
        dbname=parsed.path.lstrip("/"),
        user=parsed.username,
        password=parsed.password,
    )

    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM species")
        total = cur.fetchone()[0]

        fields = [
            "taxon_id", "common_name_ua", "order_name", "family_name",
            "conservation_status", "description_ua", "habitat_ua",
            "size_category", "migratory", "wiki_url",
        ]

        logger.info("=" * 60)
        logger.info("📊 Стан мета-інформації (%d видів)", total)
        logger.info("=" * 60)

        for field in fields:
            cur.execute(f"SELECT COUNT(*) FROM species WHERE {field} IS NOT NULL")
            count = cur.fetchone()[0]
            pct = (count / total * 100) if total > 0 else 0
            bar = "█" * int(pct / 5) + "░" * (20 - int(pct / 5))
            logger.info("  %-22s %s %3d/%d (%d%%)", field, bar, count, total, pct)

        # Повністю заповнені
        cur.execute("""
            SELECT COUNT(*) FROM species
            WHERE taxon_id IS NOT NULL
              AND common_name_ua IS NOT NULL
              AND description_ua IS NOT NULL
        """)
        full = cur.fetchone()[0]
        logger.info("")
        logger.info("  Повністю заповнені (taxon + ua_name + description): %d/%d", full, total)

        # Показати кілька прикладів
        logger.info("")
        logger.info("📋 Приклади заповнених видів:")
        cur.execute("""
            SELECT name, common_name_ua, family_name_ua, conservation_status,
                   size_category, migratory
            FROM species
            WHERE common_name_ua IS NOT NULL
              AND description_ua IS NOT NULL
            ORDER BY photo_count DESC
            LIMIT 10
        """)
        rows = cur.fetchall()
        for row in rows:
            name, ua, family, cs, size, mig = row
            mig_str = "перелітний" if mig is True else ("осілий" if mig is False else "?")
            logger.info("  %-25s %-20s %-15s %-4s %-10s %s",
                        name, ua or "—", family or "—", cs or "—", size or "—", mig_str)

    conn.close()


if __name__ == "__main__":
    main()
