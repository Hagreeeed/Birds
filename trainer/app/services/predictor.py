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

    _model_cache.clear()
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
