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
    common_name_ua VARCHAR(255),
    order_name VARCHAR(100),
    order_name_ua VARCHAR(100),
    family_name VARCHAR(100),
    family_name_ua VARCHAR(100),
    conservation_status VARCHAR(10),
    description_ua TEXT,
    fun_facts_ua TEXT,
    habitat_ua VARCHAR(255),
    size_category VARCHAR(20),
    migratory BOOLEAN,
    taxon_id BIGINT,
    wiki_url TEXT,
    meta_updated_at TIMESTAMP,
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
    test_split FLOAT,
    model_name VARCHAR(100),        -- 'efficientnetv2_s'
    num_classes INT,
    image_size INT,
    augment BOOLEAN,
    early_stopping_patience INT,

    -- Пристрій і помилки
    device VARCHAR(10),                    -- 'cpu' або 'cuda'
    error_msg TEXT,

    -- Результати
    best_val_accuracy FLOAT,
    best_epoch INT,
    model_path TEXT,                
    mapping_path TEXT,              
    charts_path TEXT,
    stopped_early BOOLEAN DEFAULT FALSE,
    test_loss FLOAT,
    test_accuracy FLOAT,
    test_top5_accuracy FLOAT,
    test_precision FLOAT,
    test_recall FLOAT,
    test_f1 FLOAT,

    status VARCHAR(20) DEFAULT 'running'  -- running / done / failed
);

-- Метрики по кожній епосі
CREATE TABLE IF NOT EXISTS training_epochs (
    id SERIAL PRIMARY KEY,
    run_id INT REFERENCES training_runs(id) ON DELETE CASCADE,
    epoch INT,
    train_loss FLOAT,
    train_accuracy FLOAT,
    val_loss FLOAT,
    val_accuracy FLOAT,
    val_top5_accuracy FLOAT,
    val_precision FLOAT,
    val_recall FLOAT,
    val_f1 FLOAT,
    learning_rate FLOAT,
    created_at TIMESTAMP DEFAULT NOW()
);
