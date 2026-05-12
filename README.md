# loyd-voice-gateway

Twilio voice gateway for Loyd/OpenClaw.

This service answers inbound phone calls, captures caller speech with Twilio `Gather`, sends the transcribed text to OpenClaw, and speaks the response back to the caller using either Twilio TTS or Azure Neural TTS.

## What it does

- Receives inbound Twilio voice webhooks
- Runs a conversational speech loop with callers
- Uses OpenClaw as the conversation brain
- Supports Twilio native TTS or Azure-generated MP3 playback
- Exposes outbound ops endpoints for SMS and phone calls
- Supports temporary date-based call forwarding
- Logs call turns locally
- Can be supervised with launchd + cloudflared + watchdog scripts

## Current implementation

- **Language:** Python
- **Framework:** FastAPI + Uvicorn
- **Main app:** `app/main.py`
- **Default port:** `8000`
- **Inbound webhook:** `/twilio/voice`
- **Speech gather callback:** `/twilio/gather`

## Quick start

### 1. Create a virtualenv

```bash
python3 -m venv venv
source venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure environment

```bash
cp .env.example .env
```

Then fill in the required secrets and runtime settings.

### 4. Run locally

```bash
./run.sh
```

Or:

```bash
./venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### 5. Verify health

```bash
curl http://127.0.0.1:8000/healthz
```

## Required external services

- Twilio account + phone number
- OpenClaw gateway with valid bearer token
- Public HTTPS ingress for Twilio callbacks
- Optional Azure Speech resource for Azure TTS mode

## Azure Container Apps / FDPO target

For the recommended Azure deployment approach, see
`docs/azure-container-apps-fdpo.md`.

The FDPO target uses Azure Container Apps, Azure Speech, private Blob Storage
access through managed identity and Private Endpoint, and app-proxied audio
playback. It intentionally avoids Blob SAS URLs and public storage access.

## Repo layout

```text
app/                 FastAPI application
app/main.py          Main service
scripts/             Copied helper scripts for deployment/reference
deploy/launchd/      macOS launchd definitions found on the source host
docs/                Rebuild and deployment notes
.env.example         Environment variable template
requirements.txt     Python dependencies frozen from working local venv
```

## Key endpoints

- `GET /healthz`
- `GET /audio/{name}`
- `POST /ops/sms`
- `POST /ops/call`
- `POST /twilio/voice`
- `POST /twilio/gather`

## Notes

- `.env`, `venv/`, and `logs/` are intentionally not committed.
- The current app is derived from a working local deployment and has now been packaged into repo form.
- For rebuild instructions, start with `docs/TECHSPEC.md`, `docs/TWILIO_SETUP.md`, `docs/rebuild-checklist.md`, and `docs/architecture.md`.
