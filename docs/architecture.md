# Architecture

## Overview

`loyd-voice-gateway` is a small FastAPI service that connects Twilio voice calls to OpenClaw.

### Call flow

1. A caller dials the Twilio number.
2. Twilio sends a webhook request to `POST /twilio/voice`.
3. The app validates the Twilio signature.
4. The app returns TwiML that starts a speech `Gather`.
5. Twilio posts speech recognition results to `POST /twilio/gather`.
6. The app sends the caller text to OpenClaw using an OpenAI-compatible chat completions endpoint.
7. The reply is spoken back using:
   - Twilio `<Say>` when `VOICE_TTS_PROVIDER=twilio`, or
   - Azure Speech generated MP3 + Twilio `<Play>` when `VOICE_TTS_PROVIDER=azure`.
8. The app prompts for the next caller utterance and loops.

## Main components

### FastAPI app
- File: `app/main.py`
- Hosts all HTTP endpoints.

### OpenClaw integration
- Uses `OPENCLAW_GATEWAY_URL`
- Uses `OPENCLAW_GATEWAY_TOKEN`
- Sets `x-openclaw-session-key` to `voice:<CallSid>` for per-call session isolation

### TTS layer
- Twilio native TTS is simplest and requires no extra audio hosting.
- Azure TTS writes MP3 files to disk and serves them via `/audio/{name}`.

For the Azure Container Apps FDPO target, Azure TTS audio should be stored in
private Blob Storage and served through app-proxied `GET /audio/{opaque-id}`
URLs. Do not use Blob SAS URLs or public Blob access in FDPO deployments. See
`docs/azure-container-apps-fdpo.md`.

### Local storage
- Call logs are written under `VOICE_LOG_DIR`
- Azure-generated audio files are written under `VOICE_AUDIO_DIR`

### Supervision
On the source machine, the service is kept alive by:
- `launchd` agent for the app
- `launchd` agent for watchdog checks
- `cloudflared` tunnel process for public ingress

## Security model

### Twilio webhook validation
Inbound Twilio requests are validated using:
- `TWILIO_AUTH_TOKEN`
- `X-Twilio-Signature`

Validation can be disabled with `ENFORCE_TWILIO_SIGNATURE=false`, but that should only be used for controlled local testing.

### Outbound ops auth
`/ops/sms` and `/ops/call` require:
- `Authorization: Bearer <OUTBOUND_API_KEY>`

## Optional forwarding mode
The app can forward inbound calls on selected dates using:
- `CALL_FORWARD_TO`
- `CALL_FORWARD_DATES`
- `CALL_FORWARD_TZ`

## Operational dependency chain
A working deployment usually requires all of these together:
1. Twilio phone number + webhook configuration
2. This FastAPI app
3. Public HTTPS ingress (currently cloudflared tunnel)
4. OpenClaw gateway availability
5. Optional Azure Speech for higher-quality TTS

## Azure Container Apps target

The recommended cloud target is Azure Container Apps with:

- external HTTPS ingress for Twilio
- custom domain for stable webhook URLs
- VNet integration
- Storage Private Endpoint
- managed identity or service-principal access to private Blob Storage
- Azure Speech for higher-quality TTS
- app-proxied audio playback from `/audio/{opaque-id}`
- Key Vault-backed secrets
- Application Insights and Log Analytics

This target is documented in `docs/azure-container-apps-fdpo.md`.
