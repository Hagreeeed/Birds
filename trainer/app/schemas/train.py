from pydantic import BaseModel, Field, model_validator
from typing import Optional
from enum import Enum

class DeviceType(str, Enum):
    cpu  = 'cpu'
    cuda = 'cuda'

class TrainRequest(BaseModel):
    epochs:     int   = Field(default=20,     ge=1,   le=200)
    batch_size: int   = Field(default=32,     ge=4,   le=256)
    lr:         float = Field(default=0.0001, gt=0.0, lt=1.0)
    val_split:  float = Field(default=0.15,   gt=0.0, lt=0.5)
    test_split: float = Field(default=0.15,   gt=0.0, lt=0.5)
    image_size: int   = Field(default=224,    ge=128, le=512)
    augment:    bool  = True
    sample_fraction: float = Field(default=1.0, gt=0.0, le=1.0)
    early_stopping_patience: int = Field(default=5, ge=0, le=100)
    early_stopping_min_delta: float = Field(default=0.0, ge=0.0, lt=1.0)

    @model_validator(mode='after')
    def validate_splits(self):
        if self.val_split + self.test_split >= 0.8:
            raise ValueError('val_split + test_split має бути менше 0.8')
        return self

class TrainStartResponse(BaseModel):
    run_id:  int
    device:  DeviceType
    status:  str = 'started'
    message: str

class EpochMetric(BaseModel):
    epoch:        int
    train_loss:   float
    train_accuracy: float | None = None
    val_loss:     float
    val_accuracy: float
    val_top5_accuracy: float | None = None
    val_precision: float | None = None
    val_recall:    float | None = None
    val_f1:        float | None = None
    learning_rate: float | None = None

class RunStatusResponse(BaseModel):
    run_id:           int
    status:           str        # running / done / failed
    device:           str
    current_epoch:    Optional[int]   = None
    total_epochs:     Optional[int]   = None
    best_val_accuracy: Optional[float] = None
    best_epoch:       Optional[int]   = None
    model_path:       Optional[str]   = None
    charts_path:      Optional[str]   = None
    stopped_early:    bool            = False
    test_loss:        Optional[float] = None
    test_accuracy:    Optional[float] = None
    test_top5_accuracy: Optional[float] = None
    test_precision:   Optional[float] = None
    test_recall:      Optional[float] = None
    test_f1:          Optional[float] = None
    epochs_history:   list[EpochMetric] = Field(default_factory=list)
