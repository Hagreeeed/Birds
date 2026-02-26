import time
import logging

import requests

import config

logger = logging.getLogger(__name__)

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "BirdDatasetParser/1.0 (educational project)",
    "Accept": "application/json",
})


def _request_with_retry(url: str, params: dict, max_retries: int = 3) -> dict:
    """GET-запит з retry та rate limiting."""
    for attempt in range(1, max_retries + 1):
        try:
            time.sleep(config.REQUEST_DELAY)
            resp = SESSION.get(url, params=params, timeout=30)
            resp.raise_for_status()
            return resp.json()
        except requests.exceptions.HTTPError as e:
            if resp.status_code == 429:
                wait = min(60, config.REQUEST_DELAY * (2 ** attempt))
                logger.warning("Rate limited, чекаємо %ds...", wait)
                time.sleep(wait)
                continue
            if resp.status_code >= 500 and attempt < max_retries:
                logger.warning("Server error %d, retry %d/%d", resp.status_code, attempt, max_retries)
                time.sleep(config.REQUEST_DELAY * 2)
                continue
            raise
        except requests.exceptions.RequestException as e:
            if attempt < max_retries:
                logger.warning("Request failed (спроба %d/%d): %s", attempt, max_retries, e)
                time.sleep(config.REQUEST_DELAY * 2)
                continue
            raise


def fetch_species_list(limit: int | None = None) -> list[dict]:
    """
    Отримати список видів птахів України через species_counts endpoint.
    Повертає список: [{"taxon_id": ..., "name": ..., "common_name": ..., "count": ...}, ...]
    """
    url = f"{config.INATURALIST_API_BASE}/observations/species_counts"
    species = []
    page = 1

    while True:
        params = {
            "place_id": config.PLACE_ID,
            "taxon_id": config.TAXON_ID,
            "quality_grade": config.QUALITY_GRADE,
            "per_page": config.PER_PAGE,
            "page": page,
        }
        logger.info("Fetching species list, page %d...", page)
        data = _request_with_retry(url, params)

        results = data.get("results", [])
        if not results:
            break

        for item in results:
            taxon = item.get("taxon", {})
            # Пропускаємо якщо немає імені або рангу "species"
            if taxon.get("rank") != "species":
                continue

            species.append({
                "taxon_id": taxon["id"],
                "name": taxon.get("name", ""),
                "common_name": taxon.get("preferred_common_name", ""),
                "count": item.get("count", 0),
            })

        # Перевірка ліміту
        if limit and len(species) >= limit:
            species = species[:limit]
            break

        # Перевірка чи є ще сторінки
        total = data.get("total_results", 0)
        if page * config.PER_PAGE >= total:
            break

        page += 1

    logger.info("Знайдено %d видів птахів", len(species))
    return species


def fetch_observations(taxon_id: int, max_photos: int = 300) -> list[dict]:
    """
    Отримати спостереження для конкретного виду.
    Повертає список спостережень з фото.
    """
    url = f"{config.INATURALIST_API_BASE}/observations"
    observations = []
    total_photos = 0
    page = 1

    while total_photos < max_photos:
        params = {
            "taxon_id": taxon_id,
            "place_id": config.PLACE_ID,
            "quality_grade": config.QUALITY_GRADE,
            "photos": "true",
            "per_page": config.PER_PAGE,
            "page": page,
            "order": "desc",
            "order_by": "votes",
        }

        logger.debug("Fetching observations for taxon %d, page %d...", taxon_id, page)
        data = _request_with_retry(url, params)

        results = data.get("results", [])
        if not results:
            break

        for obs_data in results:
            if total_photos >= max_photos:
                break

            photos_raw = obs_data.get("photos", [])
            if not photos_raw:
                continue

            # Координати
            geojson = obs_data.get("geojson") or {}
            coords = geojson.get("coordinates", [None, None])

            taxon = obs_data.get("taxon", {})

            obs = {
                "id": obs_data["id"],
                "uuid": obs_data.get("uuid"),
                "species_name": taxon.get("name", ""),
                "species_common_name": taxon.get("preferred_common_name", ""),
                "observed_at": obs_data.get("observed_on"),
                "latitude": coords[1] if len(coords) > 1 else None,
                "longitude": coords[0] if len(coords) > 0 else None,
                "quality_grade": obs_data.get("quality_grade"),
                "photos": [],
            }

            for photo in photos_raw:
                if total_photos >= max_photos:
                    break

                photo_url = photo.get("url", "")
                # Замінити розмір на medium для кращої якості
                if photo_url:
                    photo_url = photo_url.replace("/square.", f"/{config.PHOTO_SIZE}.")

                obs["photos"].append({
                    "id": photo["id"],
                    "observation_id": obs_data["id"],
                    "url": photo_url,
                })
                total_photos += 1

            observations.append(obs)

        # Перевірка чи є ще сторінки
        total = data.get("total_results", 0)
        if page * config.PER_PAGE >= total:
            break

        page += 1

    logger.debug("Отримано %d спостережень (%d фото) для taxon %d",
                 len(observations), total_photos, taxon_id)
    return observations
