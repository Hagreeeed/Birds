# Laptop Agent Setup

Use this file on the laptop after copying/cloning the project. It is written for an agent that has terminal access in the repo root.

## Goal

Restore the Birds project on the laptop with:

- Docker Postgres database restored from the latest dump.
- Dataset mounted under `dataset/`.
- Best trained top-150 model available under `models/`.
- Trainer API running for prediction and later development.

## Files That Must Be Present

These paths are ignored by Git and must be copied manually from the desktop machine:

- `dataset/`
- `models/`
- `backups/birds_latest.dump`
- `trainer/.env`

The most useful current model artifacts are:

- `models/model_20260518_074632.pth`
- `models/mapping_20260518_074632.pth`
- `models/charts_20260518_074632.png`
- `models/confusion_20260518_074632.csv`
- `models/per_class_20260518_074632.csv`
- `models/predictions_20260518_074632.csv`

Current best completed run:

- `run_id=10`
- model: `tf_efficientnetv2_s`
- classes: `150`
- test accuracy: `0.817316328363571`
- test top-5 accuracy: `0.9355128435423029`
- test F1: `0.8170244284188651`

## Fresh Setup Commands

Run these from the repo root.

```powershell
docker compose up -d db
docker compose cp backups\birds_latest.dump db:/tmp/birds_latest.dump
docker compose exec -T db psql -U birds -d birds -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"
docker compose exec -T db pg_restore -U birds -d birds /tmp/birds_latest.dump
```

If the laptop has an NVIDIA GPU with Docker Desktop GPU support:

```powershell
docker compose up -d --build trainer-gpu
```

Use:

```text
http://localhost:8002/docs
```

If the laptop does not have NVIDIA GPU support:

```powershell
docker compose up -d --build trainer-cpu
```

Use:

```text
http://localhost:8001/docs
```

## Verify Database

```powershell
docker compose exec -T db psql -U birds -d birds -c "SELECT id,status,num_classes,test_accuracy,test_f1,model_path FROM training_runs ORDER BY id DESC LIMIT 5;"
docker compose exec -T db psql -U birds -d birds -c "SELECT COUNT(*) AS active_species FROM species WHERE is_active;"
```

Expected current active class count after restore:

```text
150
```

## Verify Prediction

GPU trainer:

```powershell
curl.exe -X POST "http://localhost:8002/api/v1/predict?top_k=5&run_id=10" -F "file=@dataset\Alcedo atthis\598802654.jpg"
```

CPU trainer:

```powershell
curl.exe -X POST "http://localhost:8001/api/v1/predict?top_k=5&run_id=10" -F "file=@dataset\Alcedo atthis\598802654.jpg"
```

If that exact image is missing, choose any `.jpg` under `dataset/`.

## Important Notes

- `dataset/`, `models/`, and `backups/` are intentionally not committed to Git.
- `trainer/.env` is local and should be copied or recreated from `trainer/.env.example`.
- The latest useful model is `run_id=10`, trained on the top 150 active classes.
- The top-150 run used stratified train/validation/test split and writes detailed evaluation CSV artifacts.
- The current code skips DB photo rows where the local image file is missing.

## Useful Commands

List services:

```powershell
docker compose ps
```

Trainer logs:

```powershell
docker compose logs -f trainer-gpu
```

Stop services:

```powershell
docker compose stop
```

