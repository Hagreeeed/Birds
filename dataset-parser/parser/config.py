import os


# ── Database ──────────────────────────────────────────────
DB_URL = os.environ.get("DB_URL", "postgresql://birds:birds@localhost:5432/birds")

# ── Photos ────────────────────────────────────────────────
PHOTOS_DIR = os.environ.get("PHOTOS_DIR", "./dataset")
PHOTOS_PER_SPECIES = int(os.environ.get("PHOTOS_PER_SPECIES", "300"))

# ── iNaturalist API ───────────────────────────────────────
INATURALIST_API_BASE = "https://api.inaturalist.org/v1"
PLACE_ID = 8860          # Україна
TAXON_ID = 3             # Aves (птахи)
QUALITY_GRADE = "research"
PER_PAGE = 200           # максимум за один запит до API
REQUEST_DELAY = 1.0      # секунд між запитами (rate limiting)

# ── Фільтрація видів ─────────────────────────────────────
MIN_PHOTOS_FOR_ACTIVE = 100  # мінімум фото для is_active=TRUE
MAX_SPECIES = 300            # максимум видів для збору

# ── Photo size ────────────────────────────────────────────
# iNaturalist URL має розмір "square" за замовчуванням
# Замінюємо на "medium" для кращої якості (500px)
PHOTO_SIZE = "medium"
