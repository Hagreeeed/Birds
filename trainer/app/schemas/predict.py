from pydantic import BaseModel


class PredictionItem(BaseModel):
    rank: int
    class_index: int
    species_id: int
    name: str | None = None
    common_name: str | None = None
    probability: float


class PredictResponse(BaseModel):
    run_id: int
    model_path: str
    mapping_path: str
    image_size: int
    predictions: list[PredictionItem]


class PublicPredictResponse(BaseModel):
    run_id: int
    image_size: int
    predictions: list[PredictionItem]


class PredictionDecision(BaseModel):
    status: str
    reason: str


class PredictionThresholds(BaseModel):
    low_confidence: float
    disagreement_margin: float


class DualPredictResponse(BaseModel):
    runs: list[PublicPredictResponse]
    winner: PredictionItem | None
    alternatives: list[PredictionItem]
    decision: PredictionDecision
    thresholds: PredictionThresholds
