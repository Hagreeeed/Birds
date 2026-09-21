# Birds App Context

This file is the entrypoint for the mobile application and its public backend.
Read `AI_CONTEXT.md` for the parser, training, model artifacts, and FastAPI
trainer details. Read `DB_README.md` for table-level Postgres notes.

## Current Product

The app-facing stack adds two services to the existing parser/trainer project:

- `birds-backend/` - Spring Boot API for auth, bird search/detail, inference
  orchestration, and authenticated history.
- `birds-mobile/` - Expo React Native app with photo recognition, species
  search, history, and profile/auth tabs.

Recognition and species search are public. History requires an account.
The v1 auth flow is email/password with JWT access tokens and rotating refresh
tokens. Uploaded originals are not saved in history; the backend stores a JPEG
thumbnail plus the inference snapshot.

## Local Stack

Start the app-facing Docker services from the repo root:

```bash
docker compose up -d db
docker compose up -d --build trainer-cpu birds-backend
```

The `--build trainer-cpu` part matters after AI code changes. An old trainer
container can still expose `/api/v1/predict` while returning `404` for the new
`/api/v1/predict/dual` route.

Start the mobile client separately:

```bash
cd birds-mobile
npm install
EXPO_PUBLIC_API_URL=http://localhost:8080 npm start -- --localhost
```

Use `http://localhost:8080` for Expo web/emulator on the same machine. For a
physical phone, replace `localhost` with the LAN IP of the machine running
`birds-backend` and start Expo in a mode reachable by that phone.

Local entrypoints:

- Backend API: `http://localhost:8080`
- Trainer Swagger: `http://localhost:8001/docs`
- Expo Metro URL printed by `npm start`, commonly `exp://127.0.0.1:8081`
- Postgres: `localhost:5432`, database/user/password `birds`

`exp://...` is an Expo Go link, not a browser URL. Scan the QR code or open
that link from Expo Go on a phone in the same LAN. For a desktop browser, start
the web target instead:

```bash
cd birds-mobile
EXPO_PUBLIC_API_URL=http://localhost:8080 npm run web
```

The Expo first screen is the real app, not a landing page. Tabs are:
`Фото`, `Пошук`, `Історія`, and `Профіль`.

## App API

Public Spring endpoints:

- `POST /api/auth/register`
- `POST /api/auth/login`
- `POST /api/auth/refresh`
- `POST /api/recognitions` with multipart field `file`
- `GET /api/species/search?q=<name>`
- `GET /api/species/{id}`

JWT endpoints:

- `POST /api/auth/logout`
- `GET /api/history`
- `POST /api/history/views/{speciesId}`
- `DELETE /api/history`
- `GET /api/history/recognitions/{id}`
- `PATCH /api/history/recognitions/{id}/selection`

`POST /api/recognitions` calls the FastAPI dual inference endpoint, enriches
the returned species ids from Postgres, and persists history only when a JWT
principal is present. Search suggestions are never written to history. For authenticated users, the
mobile client records history only after a concrete species card is opened.

## Dual Inference Contract

FastAPI exposes `POST /api/v1/predict/dual`. It uses configured model run ids,
defaulting to `9,10`, and returns:

- `runs` with each model's top-k prediction list;
- `winner`, chosen from the two top predictions by probability;
- deduplicated `alternatives`;
- `decision.status`, either `confident` or `uncertain`;
- `decision.reason` and the active `thresholds`.

Default uncertainty policy:

- `PREDICTION_LOW_CONFIDENCE_THRESHOLD=0.60`: uncertain when both model top
  scores are below it.
- `PREDICTION_DISAGREEMENT_MARGIN=0.10`: uncertain when top species disagree
  and the top-score gap is smaller than it.
- `PREDICTION_RUN_IDS=10,9`: model runs used by dual inference.

## Config Files

- Backend runtime config: `birds-backend/src/main/resources/application.yml`
- Backend env sample: `birds-backend/.env.example`
- Mobile env sample: `birds-mobile/.env.example`
- Compose service wiring: `docker-compose.yml`

Never ship the compose/dev JWT secret as a production secret.

## Verification Commands

```bash
python3 -m compileall trainer/app
cd birds-backend && mvn -q -DskipTests compile
cd birds-mobile && npm run typecheck
docker compose config --quiet
```
