from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache

class Settings(BaseSettings):
    # Database
    db_host: str
    db_port: int = 5432
    db_name: str
    db_user: str
    db_password: str

    # Paths
    photos_dir: str = '/app/dataset'
    models_dir: str = '/app/models'

    # Training defaults
    default_epochs:     int   = 20
    default_batch_size: int   = 32
    default_lr:         float = 0.0001
    default_val_split:  float = 0.15

    # App
    app_env:   str = 'production'
    log_level: str = 'info'
    prediction_run_ids: str = '9,10'
    prediction_low_confidence_threshold: float = 0.60
    prediction_disagreement_margin: float = 0.10

    @property
    def db_url(self) -> str:
        return (
            f"postgresql://{self.db_user}:{self.db_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )

    model_config = SettingsConfigDict(
        env_file='.env',
        env_file_encoding='utf-8',
        case_sensitive=False,
    )

@lru_cache
def get_settings() -> Settings:
    return Settings()
