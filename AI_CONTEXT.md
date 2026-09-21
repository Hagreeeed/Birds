# AI Context

This file is the fast entrypoint for future AI agents working in this repo. Read this before scanning the whole codebase.

## Latest Transfer State

Current best practical model is `run_id=10`:

- `tf_efficientnetv2_s`
- top 150 active species
- stratified train/validation/test split
- test accuracy: `0.817316328363571`
- test top-5 accuracy: `0.9355128435423029`
- test F1: `0.8170244284188651`
- model: `models/model_20260518_074632.pth`
- mapping: `models/mapping_20260518_074632.pth`
- diagnostics:
  - `models/charts_20260518_074632.png`
  - `models/confusion_20260518_074632.csv`
  - `models/per_class_20260518_074632.csv`
  - `models/predictions_20260518_074632.csv`

Git does not include `dataset/`, `models/`, `backups/`, or local `trainer/.env`; copy those manually when moving the project. Create a fresh DB dump as `backups/birds_latest.dump` before transferring.

## Project Shape

The repo contains four app services plus Postgres:

- `dataset-parser/parser/` - parser/downloader service. It has already populated the database and downloaded images into `dataset/`.
- `trainer/` - FastAPI service for model training on CPU/GPU.
- `birds-backend/` - Spring Boot API used by the mobile client.
- `birds-mobile/` - Expo React Native client. It runs outside Compose.
- `db` - Postgres 16 service initialized from `init.sql`.

Important root files:

- `docker-compose.yml` - starts `db`, `parser`, `trainer-cpu`, `trainer-gpu`, and `birds-backend`.
- `init.sql` - database schema for observations/photos/species/training runs.
- `APP_CONTEXT.md` - mobile/backend entrypoint, startup commands, and app API notes.
- `dataset/` - local image folders mounted into containers as `/app/dataset`.
- `models/` - saved model artifacts mounted into containers as `/app/models`.
- `trainer/.env` - local env file used by trainer compose services.

## Current Trainer API

Trainer app entrypoint:

- `trainer/app/main.py`
- router: `trainer/app/api/v1/endpoints/train.py`
- core training code: `trainer/app/services/trainer.py`
- run status helper: `trainer/app/services/run_manager.py`
- request/response schemas: `trainer/app/schemas/train.py`

Endpoints:

- `POST http://localhost:8001/api/v1/train/cpu`
- `POST http://localhost:8001/api/v1/train/gpu`
- `GET http://localhost:8001/api/v1/train/status/{run_id}`
- `GET http://localhost:8001/api/v1/train/runs`
- `POST http://localhost:8001/api/v1/predict`
- `POST http://localhost:8001/api/v1/predict/dual`

Swagger UI:

- CPU trainer: `http://localhost:8001/docs`
- GPU trainer on Windows/compose: `http://localhost:8002/docs`

Current `TrainRequest` fields:

```json
{
  "epochs": 3,
  "batch_size": 16,
  "lr": 0.0001,
  "val_split": 0.15,
  "test_split": 0.15,
  "image_size": 160,
  "augment": true,
  "early_stopping_patience": 2,
  "early_stopping_min_delta": 0.001
}
```

## Recent Trainer Changes

The trainer was recently upgraded to include:

- fixed-size image preprocessing via `image_size`;
- optional training augmentation;
- separate train/validation transforms;
- train accuracy;
- validation top-5 accuracy;
- macro precision/recall/F1;
- learning-rate logging;
- PNG training charts saved to `/app/models/charts_*.png`;
- early stopping;
- runtime `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` for new training schema columns.
- separate final test split/metrics after loading the best checkpoint.

Dependency note:

- `trainer/requirements.txt` now includes `matplotlib>=3.8.0`.
- `trainer/requirements.txt` intentionally does not install `torch`/`torchvision`.
  - `Dockerfile.cpu` installs `torch==2.2.0+cpu torchvision==0.17.0+cpu` from the PyTorch CPU index.
  - `Dockerfile.gpu` starts from `pytorch/pytorch:2.2.0-cuda12.1-cudnn8-runtime`, so it should keep the CUDA PyTorch build from the base image.
- A full `docker compose up -d --build trainer-cpu` timed out while downloading the PyTorch CPU wheel from `download-r2.pytorch.org`.
- As a temporary workaround, updated `trainer/app` was copied into the existing `birds-trainer-cpu-1` container and `matplotlib` was installed inside that container with pip. A future clean rebuild is still recommended.

## Database Schema Notes

Core data flow:

- `photos.observation_id -> observations.id`
- `observations.species_name -> species.name`
- trainer selects images with:
  - `photos.downloaded = TRUE`
  - `photos.local_path IS NOT NULL`
  - `species.is_active = TRUE`

Training tables:

- `training_runs`
- `training_epochs`

New metric/artifact columns are in `init.sql` and also added at runtime by trainer code for existing DB volumes.

## Current Active-Class Setup

For the current CPU experiment, `species.is_active` was restricted to the top 10 species by downloaded photo count. They all had 300 downloaded photos:

1. `Accipiter nisus` - Eurasian Sparrowhawk
2. `Acrocephalus arundinaceus` - Great Reed Warbler
3. `Acrocephalus schoenobaenus` - Sedge Warbler
4. `Alcedo atthis` - Common Kingfisher
5. `Apus apus` - Common Swift
6. `Ardea cinerea` - Grey Heron
7. `Ardea purpurea` - Purple Heron
8. `Astur gentilis` - Eurasian Goshawk
9. `Botaurus minutus` - Little Bittern
10. `Chlidonias hybrida` - Whiskered Tern

Command used to select top 10 active classes:

```bash
docker compose exec -T db psql -U birds -d birds -c "WITH top_species AS (SELECT s.id FROM photos p JOIN observations o ON o.id=p.observation_id JOIN species s ON s.name=o.species_name WHERE p.downloaded=TRUE AND p.local_path IS NOT NULL GROUP BY s.id, s.name ORDER BY COUNT(*) DESC, s.name LIMIT 10) UPDATE species SET is_active = (id IN (SELECT id FROM top_species));"
```

## Current Running Experiment

At the time this file was created, CPU training had been started as:

```bash
curl -s -X POST http://localhost:8001/api/v1/train/cpu \
  -H 'Content-Type: application/json' \
  -d '{"epochs":3,"batch_size":16,"lr":0.0001,"val_split":0.15,"test_split":0.15,"image_size":160,"augment":true,"early_stopping_patience":2,"early_stopping_min_delta":0.001}'
```

It returned:

```json
{"run_id":3,"device":"cpu","status":"started"}
```

Useful monitoring commands:

```bash
docker compose ps
docker stats --no-stream birds-trainer-cpu-1
docker compose logs -f trainer-cpu
```

Prefer checking progress directly in Postgres while CPU training runs:

```bash
docker compose exec -T db psql -U birds -d birds -c "SELECT id,status,best_val_accuracy,best_epoch,test_accuracy,test_f1,error_msg,model_path,charts_path FROM training_runs WHERE id=3;"
docker compose exec -T db psql -U birds -d birds -c "SELECT epoch,train_loss,train_accuracy,val_loss,val_accuracy,val_f1 FROM training_epochs WHERE run_id=3 ORDER BY epoch;"
```

Reason: current CPU training runs inside an `asyncio.create_task`, but the actual training code is synchronous and CPU-bound. It can block the FastAPI event loop, so `/status/{run_id}` may hang during active CPU training.

## Prediction Endpoint

`POST /api/v1/predict` accepts a multipart image upload and returns top-k predictions from the latest successful training run by default.

Query params:

- `top_k` - default `5`, min `1`, max `10`.
- `run_id` - optional completed training run id. If omitted, latest `status='done'` run is used.

Example:

```bash
curl -s -X POST 'http://localhost:8001/api/v1/predict?top_k=5' \
  -F 'file=@dataset/Alcedo atthis/598802654.jpg'
```

Example response shape:

```json
{
  "run_id": 3,
  "model_path": "/app/models/model_20260517_064601.pth",
  "mapping_path": "/app/models/mapping_20260517_064601.pth",
  "image_size": 160,
  "predictions": [
    {
      "rank": 1,
      "class_index": 2,
      "species_id": 85,
      "name": "Alcedo atthis",
      "common_name": "Common Kingfisher",
      "probability": 0.9994888305664062
    }
  ]
}
```

Files:

- endpoint: `trainer/app/api/v1/endpoints/predict.py`
- service: `trainer/app/services/predictor.py`
- schemas: `trainer/app/schemas/predict.py`

## Dual Prediction Endpoint

`POST /api/v1/predict/dual` accepts the same multipart image field as the
single-model endpoint. It evaluates configured completed runs, defaulting to
`run_id=10` and `run_id=9`, and is the inference boundary used by the Spring
backend.

The dual response hides model paths and returns:

- `runs` - per-model top-k lists;
- `winner` - the top prediction with the highest probability;
- `alternatives` - deduplicated candidate list;
- `decision.status` and `decision.reason`;
- `thresholds` used for the decision.

Defaults come from trainer settings/env:

- `PREDICTION_RUN_IDS=10,9`
- `PREDICTION_LOW_CONFIDENCE_THRESHOLD=0.60`
- `PREDICTION_DISAGREEMENT_MARGIN=0.10`

An old `trainer-cpu` image will not have this route. Rebuild it after pulling
AI code changes:

```bash
docker compose up -d --build trainer-cpu
```

## Mobile And App Backend

The app-facing context lives in `APP_CONTEXT.md`. The important boundary is:

- Expo calls Spring only.
- Spring calls `/api/v1/predict/dual` and reads bird metadata from Postgres.
- Search and recognition stay public.
- JWT is required for history and saved uncertain-result selections.
- Spring Flyway migrations create `app_users`, `refresh_tokens`,
  `recognition_history`, legacy `search_history`, and `species_view_history`.

## Known Issues / Next Fixes

1. Move training execution off the FastAPI event loop.
   - Current API starts `asyncio.create_task(run_training(...))`.
   - `run_training` is `async`, but it performs long synchronous PyTorch work without awaits.
   - Use `asyncio.to_thread(...)`, a worker process, Celery/RQ, or make the endpoint enqueue a real background worker.

2. Make the CPU Docker build more robust.
   - The PyTorch CPU wheel download can timeout.
   - Consider adding larger pip timeout/retries or using a base image with torch already installed.

3. Avoid stale `running` rows after container restarts.
   - A previous stale run was manually marked failed.
   - On app startup, consider marking old `running` rows as `failed`/`interrupted` because in-memory tasks are gone after restart.

4. Full rebuild still needed for a clean environment.
   - The running CPU container was hot-patched after Docker build timeout.
   - Do a clean rebuild when network is stable.

## Common Commands

Start database:

```bash
docker compose up -d db
```

Start CPU trainer:

```bash
docker compose up -d trainer-cpu
```

Rebuild CPU trainer:

```bash
docker compose up -d --build trainer-cpu
```

Start app backend after trainer rebuild:

```bash
docker compose up -d --build birds-backend
```

Clear stale running runs:

```bash
docker compose exec -T db psql -U birds -d birds -c "UPDATE training_runs SET status='failed', finished_at=NOW(), error_msg='stale running run cleared manually' WHERE status='running';"
```

List top species by downloaded photos:

```bash
docker compose exec -T db psql -U birds -d birds -c "SELECT s.name, s.common_name, COUNT(*) AS downloaded_photos FROM photos p JOIN observations o ON o.id=p.observation_id JOIN species s ON s.name=o.species_name WHERE p.downloaded=TRUE AND p.local_path IS NOT NULL GROUP BY s.id, s.name, s.common_name ORDER BY downloaded_photos DESC, s.name LIMIT 20;"
```

## Windows GPU Setup

Target setup: Windows host with NVIDIA GPU, Docker Desktop using WSL2 backend, and this repo cloned/copied into a WSL Linux filesystem or a Windows folder available to Docker.

Recommended path:

1. Install/update NVIDIA driver on Windows.
2. Install Docker Desktop for Windows.
3. In Docker Desktop settings, enable WSL2 backend.
4. Make sure Docker Desktop has WSL integration enabled for the distro where the repo is used.
5. Open PowerShell or WSL terminal in the repo root.

GPU checks:

```powershell
nvidia-smi
docker run --rm --gpus all nvidia/cuda:12.1.1-base-ubuntu22.04 nvidia-smi
```

If the second command fails, Docker cannot see the GPU yet. Fix Docker Desktop/WSL/NVIDIA integration before starting `trainer-gpu`.

Start services on Windows:

```powershell
docker compose up -d db
docker compose up -d --build trainer-gpu
```

Ports:

- CPU trainer is exposed on host port `8001`.
- GPU trainer is exposed on host port `8002`, but inside the container it still listens on `8001`.
- For GPU API calls from Windows host, use `http://localhost:8002`.

Run GPU training:

```powershell
curl.exe -X POST http://localhost:8002/api/v1/train/gpu `
  -H "Content-Type: application/json" `
  -d "{\"epochs\":20,\"batch_size\":32,\"lr\":0.0001,\"val_split\":0.15,\"test_split\":0.15,\"image_size\":224,\"augment\":true,\"early_stopping_patience\":5,\"early_stopping_min_delta\":0.001}"
```

PowerShell escaping is annoying. If the JSON quoting causes trouble, use WSL/bash instead:

```bash
curl -s -X POST http://localhost:8002/api/v1/train/gpu \
  -H 'Content-Type: application/json' \
  -d '{"epochs":20,"batch_size":32,"lr":0.0001,"val_split":0.15,"test_split":0.15,"image_size":224,"augment":true,"early_stopping_patience":5,"early_stopping_min_delta":0.001}'
```

Monitor GPU training:

```powershell
docker compose logs -f trainer-gpu
docker stats birds-trainer-gpu-1
nvidia-smi
```

Check run status:

```powershell
curl.exe http://localhost:8002/api/v1/train/runs
```

If the API hangs during a long training run, inspect Postgres directly:

```powershell
docker compose exec -T db psql -U birds -d birds -c "SELECT id,status,best_val_accuracy,best_epoch,test_accuracy,test_f1,error_msg,model_path,charts_path FROM training_runs ORDER BY id DESC LIMIT 5;"
docker compose exec -T db psql -U birds -d birds -c "SELECT epoch,train_loss,train_accuracy,val_loss,val_accuracy,val_f1 FROM training_epochs WHERE run_id=<RUN_ID> ORDER BY epoch;"
```

Artifacts:

- Model checkpoints and mappings are written under `/app/models` in the container.
- On the host they appear in the repo `models/` directory because of the compose volume:
  - `model_*.pth`
  - `mapping_*.pth`
  - `charts_*.png`

Windows path/performance notes:

- For better Docker/WSL performance, prefer keeping the repo under the WSL filesystem, for example `~/Programming/Birds`, instead of `/mnt/c/...`.
- If the repo stays on `C:\...`, Docker will still work, but image loading from `dataset/` can be slower.
- Keep `dataset/` and `models/` next to `docker-compose.yml`; compose mounts them as `./dataset:/app/dataset` and `./models:/app/models`.

Common Windows GPU problems:

- `CUDA недоступна` from `/train/gpu`: container does not see NVIDIA GPU. Re-check `docker run --rm --gpus all ... nvidia-smi`.
- `could not translate host name "db"`: start DB first with `docker compose up -d db`, then restart trainer.
- PyTorch/timm model download fails: rerun after network stabilizes, or pre-warm Hugging Face/timm cache.
- Build is very large: `trainer-gpu` uses `pytorch/pytorch:2.2.0-cuda12.1-cudnn8-runtime`, so first build/download can take a while.

## Worktree Caution

There are existing uncommitted changes in trainer files and `init.sql`. Do not revert them unless the user explicitly asks.

Also `trainer/.env` exists locally and is untracked. Do not print secrets in final answers.
