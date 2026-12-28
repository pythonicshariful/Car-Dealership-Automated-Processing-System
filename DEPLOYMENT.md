# Deployment

The app is a single synchronous Flask service — a PDF upload is processed
in the request itself. No Redis, queue, or background worker is required.

## Render

`render.yaml` in this repo defines the web service:

- Build: `pip install -r requirements.txt`
- Start: `bash start.sh` (gunicorn, 2 workers, 600s timeout for AI calls)

Set these environment variables in the Render dashboard (never commit them):

| Variable | Purpose |
| --- | --- |
| `GEMINI_API_KEY` | Google Gemini / Imagen API access (required) |
| `FACEBOOK_PAGE_ID` | Facebook Page to publish to (optional) |
| `FACEBOOK_ACCESS_TOKEN` | Facebook Page access token (optional) |
| `INSTAGRAM_BUSINESS_ID` | Instagram Business/Creator account ID (optional) |
| `INSTAGRAM_ACCESS_TOKEN` | Instagram Graph API token (optional) |
| `FLASK_SECRET_KEY` | Flask session secret |

Optional tuning: `LIGHTWEIGHT_MODE=1` skips the AI vehicle render and XLSX
export and forces template-based social assets, which helps on small
free-tier instances. `TEXT_MODEL_TIMEOUT` (default 120s) and
`MAX_PARALLEL_AI_TASKS` (default 3) control Gemini call behaviour.

## Any other host

```bash
pip install -r requirements.txt
export GEMINI_API_KEY=...   # plus the optional variables above
bash start.sh               # or: python app.py for local development
```

Note: uploaded PDFs and generated assets are written to `uploads/` and
`output/` on local disk, so use a host with a writable filesystem (or mount
a persistent disk) if you need the outputs to survive restarts.
