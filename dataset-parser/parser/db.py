import time
import logging
from urllib.parse import urlparse

import psycopg2
from psycopg2.extras import execute_values

import config

logger = logging.getLogger(__name__)


def get_connection(max_retries: int = 10, retry_delay: float = 3.0):
    """Підключення до PostgreSQL з retry (чекати поки DB стартане)."""
    parsed = urlparse(config.DB_URL)
    conn_params = {
        "host": parsed.hostname,
        "port": parsed.port or 5432,
        "dbname": parsed.path.lstrip("/"),
        "user": parsed.username,
        "password": parsed.password,
    }

    for attempt in range(1, max_retries + 1):
        try:
            conn = psycopg2.connect(**conn_params)
            conn.autocommit = False
            logger.info("Підключено до PostgreSQL")
            return conn
        except psycopg2.OperationalError as e:
            if attempt == max_retries:
                raise
            logger.warning(
                "БД ще не готова (спроба %d/%d): %s", attempt, max_retries, e
            )
            time.sleep(retry_delay)


# ── Species ───────────────────────────────────────────────


def upsert_species(conn, name: str, common_name: str | None = None):
    """Додати вид або оновити common_name якщо вже існує."""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO species (name, common_name)
            VALUES (%s, %s)
            ON CONFLICT (name) DO UPDATE
                SET common_name = COALESCE(EXCLUDED.common_name, species.common_name)
            """,
            (name, common_name),
        )
    conn.commit()


def get_species_photo_count(conn, species_name: str) -> int:
    """Дізнатись скільки фото вже є для цього виду."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM photos p "
            "JOIN observations o ON p.observation_id = o.id "
            "WHERE o.species_name = %s",
            (species_name,),
        )
        return cur.fetchone()[0]


# ── Observations ──────────────────────────────────────────


def observation_exists(conn, obs_id: int) -> bool:
    """Перевірити чи спостереження вже є в БД."""
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM observations WHERE id = %s", (obs_id,))
        return cur.fetchone() is not None


def insert_observation(conn, obs: dict):
    """Вставити спостереження (ON CONFLICT DO NOTHING)."""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO observations (id, uuid, species_name, species_common_name,
                                      observed_at, latitude, longitude, quality_grade)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (
                obs["id"],
                obs.get("uuid"),
                obs["species_name"],
                obs.get("species_common_name"),
                obs.get("observed_at"),
                obs.get("latitude"),
                obs.get("longitude"),
                obs.get("quality_grade"),
            ),
        )
    conn.commit()


# ── Photos ────────────────────────────────────────────────


def insert_photo(conn, photo: dict):
    """Вставити фото (ON CONFLICT DO NOTHING)."""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO photos (id, observation_id, url)
            VALUES (%s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (photo["id"], photo["observation_id"], photo["url"]),
        )
    conn.commit()


def insert_photos_batch(conn, photos: list[dict]):
    """Вставити кілька фото одним запитом."""
    if not photos:
        return
    with conn.cursor() as cur:
        execute_values(
            cur,
            """
            INSERT INTO photos (id, observation_id, url)
            VALUES %s
            ON CONFLICT (id) DO NOTHING
            """,
            [(p["id"], p["observation_id"], p["url"]) for p in photos],
        )
    conn.commit()


def mark_photo_downloaded(conn, photo_id: int, local_path: str):
    """Позначити фото як завантажене."""
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE photos
            SET downloaded = TRUE, local_path = %s, downloaded_at = NOW()
            WHERE id = %s
            """,
            (local_path, photo_id),
        )
    conn.commit()


def get_pending_photos(conn, species_name: str | None = None) -> list[dict]:
    """Отримати фото які ще не завантажені."""
    query = """
        SELECT p.id, p.url, o.species_name
        FROM photos p
        JOIN observations o ON p.observation_id = o.id
        WHERE p.downloaded = FALSE
    """
    params = []
    if species_name:
        query += " AND o.species_name = %s"
        params.append(species_name)

    query += " ORDER BY o.species_name, p.id"

    with conn.cursor() as cur:
        cur.execute(query, params)
        rows = cur.fetchall()
    return [{"id": r[0], "url": r[1], "species_name": r[2]} for r in rows]


# ── Statistics ────────────────────────────────────────────


def update_species_photo_counts(conn):
    """Порахувати фото і оновити photo_count для кожного виду."""
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE species s
            SET photo_count = sub.cnt
            FROM (
                SELECT o.species_name, COUNT(p.id) AS cnt
                FROM photos p
                JOIN observations o ON p.observation_id = o.id
                WHERE p.downloaded = TRUE
                GROUP BY o.species_name
            ) sub
            WHERE s.name = sub.species_name
            """
        )
    conn.commit()


def deactivate_rare_species(conn, min_photos: int = 100):
    """Встановити is_active=FALSE видам з малою кількістю фото."""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE species SET is_active = FALSE WHERE photo_count < %s",
            (min_photos,),
        )
        deactivated = cur.rowcount
    conn.commit()
    return deactivated


def get_stats(conn) -> dict:
    """Отримати загальну статистику."""
    stats = {}
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM species")
        stats["total_species"] = cur.fetchone()[0]

        cur.execute("SELECT COUNT(*) FROM species WHERE is_active = TRUE")
        stats["active_species"] = cur.fetchone()[0]

        cur.execute("SELECT COUNT(*) FROM observations")
        stats["total_observations"] = cur.fetchone()[0]

        cur.execute("SELECT COUNT(*) FROM photos")
        stats["total_photos"] = cur.fetchone()[0]

        cur.execute("SELECT COUNT(*) FROM photos WHERE downloaded = TRUE")
        stats["downloaded_photos"] = cur.fetchone()[0]

    return stats
