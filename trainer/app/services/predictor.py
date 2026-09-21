from io import BytesIO
import logging

import psycopg2
import timm
import torch
from PIL import Image

from app.core.config import get_settings
from app.services.trainer import DEFAULT_IMAGE_SIZE, MODEL_NAME, build_transforms

logger = logging.getLogger(__name__)

_model_cache = {}


def _latest_done_run(db_url: str):
    conn = psycopg2.connect(db_url)
    cur = conn.cursor()
    cur.execute("""
        SELECT id, model_name, model_path, mapping_path, image_size
        FROM training_runs
        WHERE status = 'done'
          AND model_path IS NOT NULL
          AND mapping_path IS NOT NULL
        ORDER BY finished_at DESC NULLS LAST, id DESC
        LIMIT 1
    """)
    row = cur.fetchone()
    conn.close()
    return row


def _get_run(db_url: str, run_id: int):
    conn = psycopg2.connect(db_url)
    cur = conn.cursor()
    cur.execute("""
        SELECT id, model_name, model_path, mapping_path, image_size
        FROM training_runs
        WHERE id = %s
          AND status = 'done'
          AND model_path IS NOT NULL
          AND mapping_path IS NOT NULL
    """, (run_id,))
    row = cur.fetchone()
    conn.close()
    return row


def _species_info(db_url: str, species_ids: list[int]) -> dict[int, dict]:
    if not species_ids:
        return {}
    conn = psycopg2.connect(db_url)
    cur = conn.cursor()
    cur.execute(
        "SELECT id, name, common_name FROM species WHERE id = ANY(%s)",
        (species_ids,),
    )
    rows = cur.fetchall()
    conn.close()
    return {
        row[0]: {
            'name': row[1],
            'common_name': row[2],
        }
        for row in rows
    }


def _load_model(run_id: int, model_name: str, model_path: str, mapping_path: str, device):
    cache_key = (run_id, model_path, mapping_path, str(device))
    cached = _model_cache.get(cache_key)
    if cached:
        return cached

    idx_to_species = torch.load(mapping_path, map_location='cpu')
    model = timm.create_model(
        model_name or MODEL_NAME,
        pretrained=False,
        num_classes=len(idx_to_species),
    )
    model.load_state_dict(torch.load(model_path, map_location=device))
    model.to(device)
    model.eval()

    _model_cache[cache_key] = (model, idx_to_species)
    logger.info('[run %s] Prediction model loaded from %s', run_id, model_path)
    return model, idx_to_species


def predict_image(image_bytes: bytes, top_k: int = 5, run_id: int | None = None) -> dict:
    settings = get_settings()
    db_url = settings.db_url

    run = _get_run(db_url, run_id) if run_id is not None else _latest_done_run(db_url)
    if not run:
        raise ValueError('Немає готової моделі для predict')

    selected_run_id, model_name, model_path, mapping_path, image_size = run
    image_size = image_size or DEFAULT_IMAGE_SIZE
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')

    model, idx_to_species = _load_model(
        selected_run_id,
        model_name or MODEL_NAME,
        model_path,
        mapping_path,
        device,
    )

    _, transform = build_transforms(image_size=image_size, augment=False)
    image = Image.open(BytesIO(image_bytes)).convert('RGB')
    tensor = transform(image).unsqueeze(0).to(device)

    with torch.no_grad():
        logits = model(tensor)
        probs = torch.softmax(logits, dim=1)[0]
        k = min(max(top_k, 1), len(idx_to_species))
        values, indices = probs.topk(k)

    class_indices = indices.cpu().tolist()
    probabilities = values.cpu().tolist()
    species_ids = [idx_to_species[class_idx] for class_idx in class_indices]
    species = _species_info(db_url, species_ids)

    predictions = []
    for rank, (class_idx, species_id, probability) in enumerate(
        zip(class_indices, species_ids, probabilities),
        start=1,
    ):
        info = species.get(species_id, {})
        predictions.append({
            'rank': rank,
            'class_index': class_idx,
            'species_id': species_id,
            'name': info.get('name'),
            'common_name': info.get('common_name'),
            'probability': probability,
        })

    return {
        'run_id': selected_run_id,
        'model_path': model_path,
        'mapping_path': mapping_path,
        'image_size': image_size,
        'predictions': predictions,
    }


def _configured_run_ids() -> list[int]:
    settings = get_settings()
    try:
        run_ids = [int(value.strip()) for value in settings.prediction_run_ids.split(',') if value.strip()]
    except ValueError as e:
        raise ValueError('PREDICTION_RUN_IDS має містити числові run id') from e

    if len(run_ids) < 2:
        raise ValueError('Для dual predict потрібно щонайменше два run id')
    return run_ids


def _public_run(prediction: dict) -> dict:
    return {
        'run_id': prediction['run_id'],
        'image_size': prediction['image_size'],
        'predictions': prediction['predictions'],
    }


def _dedupe_alternatives(runs: list[dict], limit: int) -> list[dict]:
    by_species = {}
    for run in runs:
        for prediction in run['predictions']:
            previous = by_species.get(prediction['species_id'])
            if previous is None or prediction['probability'] > previous['probability']:
                by_species[prediction['species_id']] = prediction
    return sorted(
        by_species.values(),
        key=lambda prediction: prediction['probability'],
        reverse=True,
    )[:limit]


def _primary_alternatives(primary_run: dict, support_run: dict, limit: int) -> list[dict]:
    result = []
    seen_species = set()
    candidates = primary_run['predictions'][:2] + support_run['predictions']
    for prediction in candidates:
        species_id = prediction['species_id']
        if species_id in seen_species:
            continue
        seen_species.add(species_id)
        result.append(prediction)
        if len(result) >= limit:
            break
    return result


def predict_dual_image(image_bytes: bytes, top_k: int = 5) -> dict:
    settings = get_settings()
    runs = [
        predict_image(image_bytes=image_bytes, top_k=top_k, run_id=run_id)
        for run_id in _configured_run_ids()
    ]
    primary_run, support_run = runs[:2]
    primary_predictions = primary_run['predictions']
    support_predictions = support_run['predictions']
    if not primary_predictions:
        raise ValueError('Основна модель не повернула прогнозів')

    winner = primary_predictions[0]
    primary_runner_up = primary_predictions[1] if len(primary_predictions) > 1 else None
    support_winner = support_predictions[0] if support_predictions else None
    primary_score_gap = (
        winner['probability'] - primary_runner_up['probability']
        if primary_runner_up
        else winner['probability']
    )
    support_confirms = (
        support_winner is not None
        and support_winner['species_id'] == winner['species_id']
    )

    if winner['probability'] < settings.prediction_low_confidence_threshold:
        status = 'uncertain'
        reason = 'low_confidence'
    elif primary_runner_up and primary_score_gap < settings.prediction_disagreement_margin:
        status = 'uncertain'
        reason = 'close_primary_scores'
    elif support_winner and not support_confirms:
        status = 'uncertain'
        reason = 'support_disagreement'
    else:
        status = 'confident'
        reason = 'primary_supported' if support_confirms else 'primary_probability'

    return {
        'runs': [_public_run(run) for run in runs],
        'winner': winner,
        'alternatives': _primary_alternatives(primary_run, support_run, top_k),
        'decision': {
            'status': status,
            'reason': reason,
        },
        'thresholds': {
            'low_confidence': settings.prediction_low_confidence_threshold,
            'disagreement_margin': settings.prediction_disagreement_margin,
        },
    }
