# 🗄️ База даних — Документація

## Підключення

**Параметри:**
| Параметр | Значення |
|----------|----------|
| Host     | `localhost` (або `db` з Docker) |
| Port     | `5432` |
| Database | `birds` |
| User     | `birds` |
| Password | `birds` |

### Через Docker
```bash
# Інтерактивний psql
sudo docker compose exec db psql -U birds -d birds

# Одноразовий запит
sudo docker compose exec -T db psql -U birds -d birds -c "SELECT * FROM species LIMIT 5;"
```

### Через Python
```python
import psycopg2
conn = psycopg2.connect(host='localhost', port=5432, dbname='birds', user='birds', password='birds')
```

---

## Структура таблиць

### `species` — види птахів (300 записів)

| Колонка | Тип | Опис |
|---------|-----|------|
| `id` | SERIAL PK | Автоінкремент ID |
| `name` | VARCHAR(255) UNIQUE | Латинська назва (*Corvus cornix*) |
| `common_name` | VARCHAR(255) | Англійська назва |
| `common_name_ua` | VARCHAR(255) | Українська назва |
| `photo_count` | INT | Кількість завантажених фото |
| `is_active` | BOOLEAN | TRUE якщо ≥100 фото |
| `taxon_id` | BIGINT | ID таксона в iNaturalist |
| `order_name` | VARCHAR(100) | Ряд (лат.) — *Passeriformes* |
| `order_name_ua` | VARCHAR(100) | Ряд (укр.) — *Горобцеподібні* |
| `family_name` | VARCHAR(100) | Родина (лат.) — *Corvidae* |
| `family_name_ua` | VARCHAR(100) | Родина (укр.) — *Воронові* |
| `conservation_status` | VARCHAR(10) | IUCN статус: LC, NT, VU, EN, CR |
| `description_ua` | TEXT | Короткий опис (1 абзац з Вікіпедії) |
| `fun_facts_ua` | TEXT | Розширений опис (до 2000 символів) |
| `habitat_ua` | VARCHAR(255) | Середовище: ліс, поле, водойма, місто |
| `size_category` | VARCHAR(20) | малий / середній / великий |
| `migratory` | BOOLEAN | TRUE = перелітний, FALSE = осілий |
| `wiki_url` | TEXT | Посилання на Вікіпедію |
| `meta_updated_at` | TIMESTAMP | Коли оновлена мета-інфа |

### `observations` — спостереження з iNaturalist

| Колонка | Тип | Опис |
|---------|-----|------|
| `id` | BIGINT PK | ID спостереження в iNaturalist |
| `uuid` | UUID UNIQUE | UUID спостереження |
| `species_name` | VARCHAR(255) | Латинська назва виду |
| `species_common_name` | VARCHAR(255) | Англійська назва |
| `observed_at` | TIMESTAMP | Дата спостереження |
| `latitude` | FLOAT | Широта |
| `longitude` | FLOAT | Довгота |
| `quality_grade` | VARCHAR(50) | Завжди `research` |

### `photos` — фотографії

| Колонка | Тип | Опис |
|---------|-----|------|
| `id` | BIGINT PK | ID фото в iNaturalist |
| `observation_id` | BIGINT FK → observations | Зв'язок зі спостереженням |
| `url` | TEXT | URL фото на iNaturalist CDN |
| `local_path` | TEXT | Локальний шлях на диску |
| `downloaded` | BOOLEAN | TRUE = завантажено |
| `downloaded_at` | TIMESTAMP | Коли завантажено |

### App tables — авторизація та історія

Spring backend створює app-таблиці через Flyway. Вони живуть у тій самій
Postgres БД, але не змінюють джерело bird metadata: `species`, `observations`
і `photos` лишаються каталогом для parser/trainer/app.

| Таблиця | Призначення |
|---------|-------------|
| `app_users` | email/password користувачі для історії |
| `refresh_tokens` | hashed refresh tokens з ротацією і revoke timestamp |
| `recognition_history` | thumbnail, winner/selected species, confidence, AI JSON snapshot, model run ids |
| `search_history` | legacy-таблиця старих пошукових записів; нові пошуки сюди не додаються |
| `species_view_history` | конкретні види, картки яких відкрив користувач |

`recognition_history.thumbnail` містить зменшену JPEG-копію. Оригінальне
користувацьке фото backend не зберігає.

`recognition_history.ai_snapshot` має тип `JSONB`; це повна відповідь dual
inference на момент збереження історії.

---

## Корисні запити

### Статистика
```sql
-- Загальна статистика
SELECT
  (SELECT COUNT(*) FROM species) AS видів,
  (SELECT COUNT(*) FROM species WHERE is_active) AS активних,
  (SELECT COUNT(*) FROM observations) AS спостережень,
  (SELECT COUNT(*) FROM photos WHERE downloaded) AS фото;

-- Топ-10 видів за кількістю фото
SELECT name, common_name_ua, photo_count, is_active
FROM species ORDER BY photo_count DESC LIMIT 10;
```

### Пошук видів
```sql
-- Знайти вид по українській назві
SELECT * FROM species WHERE common_name_ua ILIKE '%синиця%';

-- Всі перелітні птахи
SELECT name, common_name_ua, family_name_ua
FROM species WHERE migratory = TRUE ORDER BY name;

-- Рідкісні види (VU, EN, CR)
SELECT name, common_name_ua, conservation_status
FROM species WHERE conservation_status IN ('VU', 'EN', 'CR');
```

### Таксономія
```sql
-- Скільки видів у кожній родині
SELECT family_name_ua, family_name, COUNT(*) AS видів
FROM species WHERE family_name IS NOT NULL
GROUP BY family_name_ua, family_name
ORDER BY видів DESC LIMIT 15;

-- Всі ряди птахів
SELECT DISTINCT order_name, order_name_ua
FROM species WHERE order_name IS NOT NULL
ORDER BY order_name;
```

### Фото
```sql
-- Скільки фото на диску для конкретного виду
SELECT COUNT(*) FROM photos p
JOIN observations o ON p.observation_id = o.id
WHERE o.species_name = 'Corvus cornix' AND p.downloaded = TRUE;

-- Шлях до фото конкретного виду
SELECT p.local_path FROM photos p
JOIN observations o ON p.observation_id = o.id
WHERE o.species_name = 'Parus major' AND p.downloaded = TRUE
LIMIT 5;
```

---

## Управління Docker

```bash
# Запустити БД
sudo docker compose up -d db

# Зупинити БД (дані зберігаються)
sudo docker compose stop db

# Зупинити і ВИДАЛИТИ ВСІ ДАНІ
sudo docker compose down -v

# Перевірити статус
sudo docker compose ps
```

### App backend і mobile

Backend піднімається в Compose та використовує ту саму БД:

```bash
docker compose up -d --build trainer-cpu birds-backend
```

Backend API доступний на `http://localhost:8080`. Mobile клієнт запускається
окремо з `birds-mobile/`; його base URL задає `EXPO_PUBLIC_API_URL`.
