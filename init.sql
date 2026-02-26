-- Спостереження
CREATE TABLE IF NOT EXISTS observations (
    id BIGINT PRIMARY KEY,
    uuid UUID UNIQUE,
    species_name VARCHAR(255),
    species_common_name VARCHAR(255),
    observed_at TIMESTAMP,
    latitude FLOAT,
    longitude FLOAT,
    quality_grade VARCHAR(50)
);

-- Фото
CREATE TABLE IF NOT EXISTS photos (
    id BIGINT PRIMARY KEY,
    observation_id BIGINT REFERENCES observations(id),
    url TEXT,
    local_path TEXT,
    downloaded BOOLEAN DEFAULT FALSE,
    downloaded_at TIMESTAMP
);

-- Класи для моделі
CREATE TABLE IF NOT EXISTS species (
    id SERIAL PRIMARY KEY,
    name VARCHAR(255) UNIQUE,
    common_name VARCHAR(255),
    photo_count INT DEFAULT 0,
    is_active BOOLEAN DEFAULT TRUE
);

-- Індекси для швидкого пошуку
CREATE INDEX IF NOT EXISTS idx_photos_observation_id ON photos(observation_id);
CREATE INDEX IF NOT EXISTS idx_photos_downloaded ON photos(downloaded);
CREATE INDEX IF NOT EXISTS idx_observations_species_name ON observations(species_name);
CREATE INDEX IF NOT EXISTS idx_species_name ON species(name);
CREATE INDEX IF NOT EXISTS idx_species_is_active ON species(is_active);
-- Запуски тренування
CREATE TABLE IF NOT EXISTS training_runs (
    id SERIAL PRIMARY KEY,
    started_at TIMESTAMP DEFAULT NOW(),
    finished_at TIMESTAMP,

    -- Гіперпараметри
    epochs INT,
    batch_size INT,
    learning_rate FLOAT,
    val_split FLOAT,
    model_name VARCHAR(100),        -- 'efficientnetv2_s'
    num_classes INT,

    -- Пристрій і помилки
    device VARCHAR(10),                    -- 'cpu' або 'cuda'
    error_msg TEXT,

    -- Результати
    best_val_accuracy FLOAT,
    best_epoch INT,
    model_path TEXT,                
    mapping_path TEXT,              

    status VARCHAR(20) DEFAULT 'running'  -- running / done / failed
);

-- Метрики по кожній епосі
CREATE TABLE IF NOT EXISTS training_epochs (
    id SERIAL PRIMARY KEY,
    run_id INT REFERENCES training_runs(id) ON DELETE CASCADE,
    epoch INT,
    train_loss FLOAT,
    val_loss FLOAT,
    val_accuracy FLOAT,
    created_at TIMESTAMP DEFAULT NOW()
);
