# Loyd Voice Gateway — Current State Handoff

_Last verified locally: 2026-05-12_

## Executive Summary

The source implementation of `loyd-voice-gateway` originated as a local-only project at:

- `/Users/loyd/Projects/loyd-voice-gateway`

It has now been packaged into a repo-friendly structure, but the original deployment model was local and machine-specific.

## What the application does

This is a lightweight Python FastAPI service that acts as a Twilio voice webhook gateway for Loyd/OpenClaw.

Core behavior:
1. Twilio receives an inbound phone call.
2. Twilio POSTs to `/twilio/voice`.
3. The app returns TwiML with a speech `Gather` prompt.
4. Twilio POSTs speech results to `/twilio/gather`.
5. The app sends the recognized speech to OpenClaw using the OpenAI-compatible chat endpoint.
6. The app speaks the response back to the caller using either:
   - Twilio built-in TTS, or
   - Azure Neural TTS rendered to MP3 and served from `/audio/{name}`.
7. The app loops back into another `Gather` turn.

It also supports:
- outbound SMS via `/ops/sms`
- outbound phone calls via `/ops/call`
- optional date-based call forwarding
- local call transcript logging
- local audio file hosting for Azure-generated speech
- watchdog monitoring + Telegram alerting

## Main implementation files

- `app/main.py`
- `.env.example`
- `run.sh`
- `start_voice_gateway.sh`
- `watchdog_voice.sh`
- `healthcheck_voice.sh`

## Framework / libraries observed from the working local environment

- `fastapi==0.128.8`
- `uvicorn==0.39.0`
- `python-dotenv==1.2.1`
- `httpx==0.28.1`
- `twilio==9.10.2`
- `pydantic==2.12.5`

See also `requirements.txt` for the frozen environment.

## Endpoint inventory

### Health
- `GET /healthz`

### Static audio hosting
- `GET /audio/{name}`

### Authenticated operations API
- `POST /ops/sms`
- `POST /ops/call`

### Twilio webhook endpoints
- `POST /twilio/voice`
- `POST /twilio/gather`

## OpenClaw integration

The app sends caller speech to the OpenClaw gateway using:
- `OPENCLAW_GATEWAY_URL`
- `OPENCLAW_GATEWAY_TOKEN`

Observed default URL:
- `http://127.0.0.1:18789/v1/chat/completions`

Important behavior:
- each call gets session isolation using `voice:<CallSid>`
- a short voice-specific system prompt is injected
- if OpenClaw is unreachable, the caller gets a graceful fallback spoken error

## TTS modes

### Twilio native TTS
Used when:
- `VOICE_TTS_PROVIDER=twilio`

### Azure Neural TTS
Used when:
- `VOICE_TTS_PROVIDER=azure`

Behavior:
- generates MP3 using Azure Speech REST API
- saves MP3 to local audio folder
- returns TwiML `<Play>` pointing Twilio to `PUBLIC_BASE_URL/audio/<file>`

## Environment variables

See:
- `.env.example`
- `docs/env-vars.md`

Core groups:
- Twilio auth/webhook security
- OpenClaw gateway config
- TTS provider config
- outbound ops API auth
- logging/audio paths
- optional call forwarding

## Original local runtime/process model

### App start scripts
- `run.sh`
- `start_voice_gateway.sh`

### launchd services found on the source machine
- `ai.loyd.voice-gateway`
- `ai.loyd.voice-watchdog`
- `ai.loyd.cloudflared-voice`

Copies of the source launchd files are included under:
- `deploy/launchd/`

## Monitoring / watchdog

The watchdog script:
- checks `http://127.0.0.1:8000/healthz`
- checks for a running `cloudflared tunnel run loyd-voice` process
- tracks consecutive failures
- sends Telegram alerts using OpenClaw CLI after repeated failures
- sends a recovery alert when the stack becomes healthy again

## External dependencies

A rebuild in another environment will require:
1. Twilio account + voice-capable phone number
2. OpenClaw gateway reachable from the app host
3. Public HTTPS ingress for Twilio webhooks
4. Optional Azure Speech resource
5. Process supervisor appropriate for the target environment

## Rebuild guidance

Start here:
- `docs/rebuild-checklist.md`
- `docs/architecture.md`
- `docs/deployment-macos.md`
