# Travel Itinerary Generator

A web app that plans multi-city trips. Choose your cities, dates, budget and interests to get a day-by-day plan with sights, restaurants, places to stay, weather and a map. Each trip is saved and has its own link.

**Built with:** React, TypeScript, FastAPI, PostgreSQL, Docker, GitHub Actions, AWS

**Data from:** OpenStreetMap, Wikidata and Open-Meteo, with no API keys needed. A Gemini key adds written trip notes.

## Run it

With [Docker](https://docs.docker.com/get-started/get-docker/) running:

```bash
docker compose up --build
```

Open http://localhost:8000. To add Gemini notes, copy `.env.example` to `.env` and fill in `GEMINI_API_KEY` first.

## Develop

Needs Python 3.10+ and Node 22+.

```bash
cp .env.example .env
docker compose up -d db
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements-dev.txt
.venv/bin/uvicorn app.main:app --app-dir backend --reload
```

In a second terminal, start the website at http://localhost:5173:

```bash
npm --prefix frontend ci
npm --prefix frontend run dev
```

Run the tests:

```bash
docker compose exec db createdb -U trips trips_test   # first time only
cd backend
TEST_DATABASE_URL=postgresql://trips:trips@localhost:5433/trips_test ../.venv/bin/python -m pytest
```

## Deploy to AWS

This creates paid resources (ECS, a load balancer and RDS).

1. In AWS CloudFormation, create a stack named `travel-itinerary` from `deploy/aws.yml`.
2. In the GitHub repo, under Settings > Secrets and variables > Actions > Variables, add `AWS_REGION` and `AWS_DEPLOY_ROLE` (the stack's `DeployRole` output).
3. Push to `main`. GitHub Actions runs the tests, deploys the app and shows its address in the run summary.

To remove it, delete the ECS service first, then the stack. AWS keeps a final database snapshot.

## Original version

The Colab notebook this project started from is in `legacy/`.
