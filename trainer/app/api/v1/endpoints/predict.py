from fastapi import APIRouter, File, HTTPException, Query, UploadFile

from app.schemas.predict import DualPredictResponse, PredictResponse
from app.services.predictor import predict_dual_image, predict_image

router = APIRouter()


@router.post('', response_model=PredictResponse, summary='Розпізнати птаха на фото')
async def predict(
    file: UploadFile = File(...),
    top_k: int = Query(default=5, ge=1, le=10),
    run_id: int | None = Query(default=None),
):
    if file.content_type and not file.content_type.startswith('image/'):
        raise HTTPException(status_code=422, detail='Потрібен image файл')

    try:
        image_bytes = await file.read()
        return predict_image(image_bytes=image_bytes, top_k=top_k, run_id=run_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f'Predict failed: {e}') from e


@router.post('/dual', response_model=DualPredictResponse, summary='Розпізнати птаха двома моделями')
async def predict_dual(
    file: UploadFile = File(...),
    top_k: int = Query(default=5, ge=1, le=10),
):
    if file.content_type and not file.content_type.startswith('image/'):
        raise HTTPException(status_code=422, detail='Потрібен image файл')

    try:
        image_bytes = await file.read()
        return predict_dual_image(image_bytes=image_bytes, top_k=top_k)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f'Dual predict failed: {e}') from e
