from pydantic import BaseModel, Field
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

class TrainStartResponse(BaseModel):
    run_id:  int
    device:  DeviceType
    status:  str = 'started'
    message: str

class EpochMetric(BaseModel):
    epoch:        int
    train_loss:   float
    val_loss:     float
    val_accuracy: float

class RunStatusResponse(BaseModel):
    run_id:           int
    status:           str        # running / done / failed
    device:           str
    current_epoch:    Optional[int]   = None
    total_epochs:     Optional[int]   = None
    best_val_accuracy: Optional[float] = None
    best_epoch:       Optional[int]   = None
    model_path:       Optional[str]   = None
    epochs_history:   list[EpochMetric] = []
