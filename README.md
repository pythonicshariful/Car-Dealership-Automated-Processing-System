# Car Dealership Automated Processing System

[![CI](https://github.com/pythonicshariful/Car-Dealership-Automated-Processing-System/actions/workflows/ci.yml/badge.svg)](https://github.com/pythonicshariful/Car-Dealership-Automated-Processing-System/actions/workflows/ci.yml)

An end-to-end AI automation product for a car dealership: upload a vehicle
sales PDF and the system extracts the vehicle data with Google Gemini, then
generates the marketing assets a salesperson would otherwise make by hand —
structured data exports, branded social-media images, a customer offer PDF
and a landing page — and can publish them directly to Facebook and
Instagram.

I built this as a complete product, not a demo script: web UI, CLI, AI
pipeline, asset generation, social publishing and deployment config are all
in this repo.

## Pipeline

```mermaid
flowchart LR
    A[Sales PDF upload<br/>Flask web UI or CLI] --> B[Gemini extraction<br/>PDF to structured JSON]
    B --> C[Sanitised vehicle record<br/>model, price, mileage, equipment]
    C --> D[Data exports<br/>JSON + Excel]
    C --> E[Brand kit + offer copy<br/>Gemini-generated]
    E --> F[Social images<br/>Pillow templates or Imagen API]
    E --> G[Customer offer PDF<br/>ReportLab]
    E --> H[Landing page<br/>HTML]
    F --> I[Facebook / Instagram<br/>Graph API publishing]
```

## What it does

- **AI document extraction** — sends the sales PDF to Gemini
  (`gemini-2.5-flash`) with a strict JSON schema prompt, parses and
  sanitises the result (model, price, mileage, first registration,
  equipment, salesperson). German-language dealership PDFs are the target
  format.
- **Structured exports** — `vehicle_info.json` and `vehicle_info.xlsx`
  (pandas/openpyxl) for downstream systems.
- **AI marketing generation** — Gemini writes the brand kit (colours,
  tagline) and German offer copy; social images are rendered with Pillow
  templates (Facebook 1200×628, Instagram 1080×1080) or generated via the
  Imagen API (`imagen-4.0-generate-001`), selectable per run.
- **Customer offer PDF** — branded A4 offer document built with ReportLab.
- **Landing page** — responsive HTML page per vehicle.
- **Social publishing** — Facebook Page photo posts and Instagram media
  publishing via the Graph API, with AI-generated captions and hashtags.
- **Parallel AI calls** — independent generation steps run concurrently
  (configurable worker count) with per-call timeouts.
- **Lightweight mode** — `LIGHTWEIGHT_MODE=1` skips the AI vehicle render
  and XLSX export and forces template assets, for small/free-tier hosts.

## Tech stack

| Layer | Tools |
| --- | --- |
| Backend / web | Python, Flask, gunicorn |
| AI | Google Gemini (`google-generativeai`), Imagen (`google-genai`) |
| Data | pandas, openpyxl, JSON |
| Assets | Pillow, ReportLab, HTML templates |
| Integrations | Facebook Graph API, Instagram Graph API, requests |
| Deployment | Render (`render.yaml`), Procfile, `start.sh` |

## Project structure

```
app.py             Flask web app: upload, results, download, share endpoints
extractor.py       AI pipeline: extraction, brand kit, assets, offer PDF, CLI
social_publish.py  Facebook / Instagram publishing + AI captions
settings.py        Environment-based configuration (no secrets in repo)
templates/         Web UI template
tests/             pytest suite (external APIs mocked)
config.py.example  Configuration placeholders / env var documentation
DEPLOYMENT.md      Deployment guide
```

## Run it

```bash
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

export GEMINI_API_KEY=your-key  # required
python app.py                   # http://localhost:5000
```

CLI instead of the web UI:

```bash
python extractor.py --pdf path/to/vehicle.pdf
python extractor.py --folder path/to/pdfs/ --watch --interval 5
python extractor.py --pdf path/to/vehicle.pdf --image-mode api
```

## Configuration

All configuration is via environment variables (a gitignored `.env` file or
local `config.py` also works — see `config.py.example`). Real keys/tokens
must never be committed.

| Variable | Required | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` | Yes | Gemini + Imagen API access |
| `FACEBOOK_PAGE_ID` | For publishing | Facebook Page ID |
| `FACEBOOK_ACCESS_TOKEN` | For publishing | Facebook Page access token |
| `INSTAGRAM_BUSINESS_ID` | For publishing | Instagram Business/Creator ID |
| `INSTAGRAM_ACCESS_TOKEN` | For publishing | Instagram Graph API token |
| `FLASK_SECRET_KEY` | Recommended | Flask session secret |
| `LIGHTWEIGHT_MODE` | No | `1` = template assets only, no AI render/XLSX |
| `TEXT_MODEL_TIMEOUT` | No | Seconds per Gemini text call (default 120) |
| `MAX_PARALLEL_AI_TASKS` | No | Parallel AI generation workers (default 3) |

## Outputs per PDF

Each run creates `output/<pdf>_<timestamp>/` containing `vehicle_info.json`,
`vehicle_info.xlsx`, `brand_identity.json`, `facebook_post.jpg`,
`instagram_post.jpg`, `customer_offer.pdf`, `landing_page.html` and, when
enabled, the AI `vehicle_render.jpg` and brand logo.

## Testing

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest tests/ -q
```

The pytest suite (32 tests) covers environment-based settings, the
extractor's parsing/sanitising helpers, Flask upload/share route
validation, and Facebook/Instagram publishing payloads and error handling.
All external APIs (Gemini, Facebook, Instagram) are mocked, so the suite
runs offline with no API keys. Live Gemini PDF processing and real social
publishing are not covered by the automated tests.

## Status and limitations

- Processing is synchronous: one PDF is processed inside the upload
  request (gunicorn timeout is set accordingly). A queue/worker split is
  the natural next step for high volume.
- Uploaded PDFs and generated assets are stored on local disk
  (`uploads/`, `output/`); a multi-instance deployment would need object
  storage.
- Extraction quality depends on the source PDF being text-based and on
  Gemini API availability/credits.
- There is no public live demo at the moment; screenshots or a walkthrough
  video are available on request.

## What I built

Designed and coded the full system end to end: the Gemini extraction
pipeline with schema-constrained prompting and response sanitising, the
parallel asset-generation stage, Pillow/ReportLab rendering, Facebook and
Instagram Graph API publishing, the Flask upload/results UI, the CLI with
folder-watch mode, environment-based configuration, and the Render
deployment setup.
