# TECHSPEC.md — LLM Builder Specification for `loyd-voice-gateway`

## 1. Purpose

This document is written for an engineer or LLM that needs to **recreate, migrate, or extend** the `loyd-voice-gateway` service in another environment.

Assume you are starting with this repository and need to produce a working deployment without relying on hidden local knowledge.

## 2. Product Summary

`loyd-voice-gateway` is a Python FastAPI service that bridges:
- **Twilio Voice** for telephony
- **OpenClaw** for conversational intelligence
- **Twilio TTS or Azure Speech TTS** for spoken responses

The core user experience:
1. A person calls a Twilio number.
2. Twilio sends the call webhook to this service.
3. The service prompts the caller for speech.
4. Twilio transcribes the speech and posts it back.
5. The service sends the text to OpenClaw.
6. The OpenClaw reply is spoken back to the caller.
7. The service continues the conversation in a loop.

## 3. Non-Goals

This service is **not** intended to:
- perform native speech-to-text locally
- host a full contact-center platform
- manage OpenClaw deployment itself
- replace Twilio telephony infrastructure
- persist conversations in a database

## 4. Current Source of Truth

Primary implementation:
- `app/main.py`

Supporting artifacts:
- `.env.example`
- `requirements.txt`
- `run.sh`
- `start_voice_gateway.sh`
- `watchdog_voice.sh`
- `deploy/launchd/*.plist`
- `docs/*.md`

If repo docs and code disagree, **treat `app/main.py` as the runtime truth**.

## 5. Functional Requirements

### 5.1 Inbound voice webhook
The service must expose:
- `POST /twilio/voice`

Behavior:
- validate the Twilio signature when enabled
- create a TwiML response
- if forwarding mode is active, forward the call
- otherwise start a speech `Gather`
- greet the caller with a short spoken prompt

### 5.2 Speech gather callback
The service must expose:
- `POST /twilio/gather`

Behavior:
- validate the Twilio signature when enabled
- read `SpeechResult` from the form payload
- trim/cap the user text before sending upstream
- send the caller utterance to OpenClaw
- speak the response back
- ask whether the caller needs anything else
- continue the loop using another `Gather`

### 5.3 Health endpoint
The service must expose:
- `GET /healthz`

Behavior:
- return JSON showing the service is up
- include the active TTS provider

### 5.4 Audio hosting endpoint
The service must expose:
- `GET /audio/{name}`

Behavior:
- serve generated MP3 files
- reject invalid file names
- return 404 when missing

This endpoint is required for **Azure TTS mode** because Twilio must fetch generated audio over HTTPS.

### 5.5 Authenticated outbound operations
The service must expose:
- `POST /ops/sms`
- `POST /ops/call`

Behavior:
- require `Authorization: Bearer <OUTBOUND_API_KEY>`
- use Twilio REST API to send SMS or place calls

## 6. Conversation Brain Integration

### 6.1 Upstream dependency
The service expects an OpenAI-compatible chat completions endpoint, currently OpenClaw.

Environment variables:
- `OPENCLAW_GATEWAY_URL`
- `OPENCLAW_GATEWAY_TOKEN`

### 6.2 Request shape
The app sends a payload with:
- `model`
- `messages`
- `user`
- optional `max_tokens`

### 6.3 Session isolation
Each phone call must remain isolated from other calls.

Current strategy:
- `x-openclaw-session-key: voice:<CallSid>`
- `user: voice:<CallSid>`

Preserve equivalent behavior in any rebuild.

### 6.4 Fallback behavior
If OpenClaw is unreachable:
- do not crash the call flow
- speak a graceful error message to the caller

If no token is configured:
- current implementation falls back to simple echo behavior

## 7. TTS Requirements

### 7.1 Supported modes
The service supports exactly two TTS modes:
- `twilio`
- `azure`

Set by:
- `VOICE_TTS_PROVIDER`

### 7.2 Twilio TTS mode
When `VOICE_TTS_PROVIDER=twilio`:
- respond using TwiML `<Say>`
- use configured voice/language

Variables:
- `TWILIO_TTS_VOICE`
- `TWILIO_TTS_LANGUAGE`

### 7.3 Azure TTS mode
When `VOICE_TTS_PROVIDER=azure`:
- generate SSML
- call Azure Speech REST API
- write MP3 to local storage
- return TwiML `<Play>` pointing to a public `https://.../audio/...` URL

Variables:
- `AZURE_SPEECH_KEY`
- `AZURE_SPEECH_REGION`
- `AZURE_TTS_VOICE`
- `AZURE_TTS_FORMAT`
- `PUBLIC_BASE_URL`

### 7.4 Fallback on Azure failure
If Azure TTS fails:
- log the error
- fall back to Twilio `<Say>`

## 8. Security Requirements

### 8.1 Twilio webhook validation
Inbound webhook validation is controlled by:
- `ENFORCE_TWILIO_SIGNATURE`

When enabled:
- require `X-Twilio-Signature`
- validate the request with `TWILIO_AUTH_TOKEN`
- reject invalid requests with 403

### 8.2 Outbound ops auth
The `/ops/*` routes must reject calls when:
- bearer token is missing
- bearer token is invalid
- `OUTBOUND_API_KEY` is not configured

### 8.3 Secret handling
Do not commit:
- `.env`
- real tokens
- Azure keys
- Twilio secrets
- OpenClaw bearer tokens

## 9. Data and Storage Requirements

### 9.1 Call logs
The service writes plain-text call logs to:
- `VOICE_LOG_DIR`

Current format:
- one markdown file per session/call SID
- append `## user` / `## assistant` sections

### 9.2 Generated audio
Azure-generated MP3 files are stored in:
- `VOICE_AUDIO_DIR`

No cleanup policy is implemented in the current version.
A future implementation may add retention or garbage collection.

## 10. Environment Variables

Minimum expected environment surface:

### Twilio
- `TWILIO_ACCOUNT_SID`
- `TWILIO_AUTH_TOKEN`
- `TWILIO_FROM_NUMBER`
- `ENFORCE_TWILIO_SIGNATURE`

### OpenClaw
- `OPENCLAW_GATEWAY_URL`
- `OPENCLAW_GATEWAY_TOKEN`
- `VOICE_MODEL_ID`
- `VOICE_MAX_TOKENS`
- `VOICE_SYSTEM_PROMPT`

### TTS
- `VOICE_TTS_PROVIDER`
- `TWILIO_TTS_VOICE`
- `TWILIO_TTS_LANGUAGE`
- `AZURE_SPEECH_KEY`
- `AZURE_SPEECH_REGION`
- `AZURE_TTS_VOICE`
- `AZURE_TTS_FORMAT`
- `VOICE_TTS_MAX_CHARS`
- `PUBLIC_BASE_URL`

### Operations and storage
- `OUTBOUND_API_KEY`
- `VOICE_LOG_DIR`
- `VOICE_AUDIO_DIR`
- `MAX_ECHO_CHARS`

### Optional forwarding
- `CALL_FORWARD_TO`
- `CALL_FORWARD_DATES`
- `CALL_FORWARD_TZ`

See also:
- `.env.example`
- `docs/env-vars.md`

## 11. HTTP Contract Details

### 11.1 `POST /twilio/voice`
Expected input:
- Twilio `application/x-www-form-urlencoded` webhook payload

Expected output:
- `application/xml` TwiML

### 11.2 `POST /twilio/gather`
Expected input:
- Twilio form payload containing `SpeechResult` and `CallSid`

Expected output:
- `application/xml` TwiML

### 11.3 `POST /ops/sms`
Expected JSON:
```json
{
  "to": "+18135551212",
  "body": "Hello from Loyd"
}
```

Expected success response:
```json
{
  "ok": true,
  "sid": "SM...",
  "status": "queued"
}
```

### 11.4 `POST /ops/call`
Expected JSON:
```json
{
  "to": "+18135551212",
  "message": "Hi, this is Loyd calling with a quick update."
}
```

Expected success response:
```json
{
  "ok": true,
  "sid": "CA...",
  "status": "queued"
}
```

## 12. Build and Runtime Expectations

### 12.1 Language/runtime
- Python 3.11+ recommended for rebuilds
- current repo has a frozen `requirements.txt`

### 12.2 App server
Current startup command:
```bash
./venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### 12.3 Public ingress
Twilio must be able to reach:
- `POST /twilio/voice`
- `POST /twilio/gather`
- `GET /audio/{name}` when Azure TTS is enabled

The original working environment used Cloudflare Tunnel.
Equivalent ingress is acceptable if it provides stable public HTTPS.

## 13. Deployment Models

### 13.1 Original source deployment
The original host used:
- macOS
- `launchd`
- `cloudflared tunnel run loyd-voice`
- local virtualenv
- local watchdog script

### 13.2 Acceptable rebuild target
A rebuilt deployment may use:
- macOS + launchd
- Linux + systemd
- Docker Compose
- container orchestration

But the implementation must preserve the functional behavior defined in this spec.

## 14. Watchdog / Monitoring Behavior

The source deployment included a watchdog script that:
- checks local `/healthz`
- checks that `cloudflared` is running
- counts consecutive failures
- sends alerts after 3 failures
- sends a recovery alert when healthy again

This behavior is **part of the operational deployment**, not the core HTTP app.
A rebuild can preserve or replace it with equivalent monitoring.

## 15. Known Gaps / Technical Debt

These are true of the current source and should be understood by a rebuilder:

1. No automated tests are included.
2. No containerization is included yet.
3. No database or durable structured storage exists.
4. Audio files are written to local disk with no cleanup job.
5. The app is mostly implemented in one file.
6. `VOICE_AGENT_ID` exists in env but is not meaningfully wired in the main request path.
7. The launchd artifacts contain machine-specific absolute paths.

## 16. Recommended Rebuild Order

If you are another LLM or engineer rebuilding this system, follow this order:

1. Clone the repository.
2. Read `app/main.py` completely.
3. Read `docs/env-vars.md`, `docs/architecture.md`, and this file.
4. Create `.env` from `.env.example`.
5. Stand up the app locally and confirm `/healthz`.
6. Configure public HTTPS ingress.
7. Point Twilio voice webhook to `/twilio/voice`.
8. Validate a real inbound phone call.
9. If using Azure TTS, validate Twilio can fetch `/audio/...` successfully.
10. Add process supervision and monitoring appropriate to the target environment.

## 17. Acceptance Criteria for a Successful Rebuild

A rebuild should be considered successful only if all of the following are true:

1. `GET /healthz` returns success.
2. Twilio can call the public number and receive a greeting.
3. Caller speech is captured and sent to OpenClaw.
4. OpenClaw response is spoken back to the caller.
5. Multi-turn conversation works.
6. Twilio signature validation works when enabled.
7. `/ops/sms` works with a valid bearer token.
8. `/ops/call` works with a valid bearer token.
9. Azure TTS mode works if configured.
10. Failure of OpenClaw or Azure TTS degrades gracefully instead of breaking the entire call flow.

## 18. Nice-to-Have Next Improvements

Not required for parity, but recommended:
- split `app/main.py` into modules
- add unit tests and webhook integration tests
- add Docker support
- add log rotation / audio retention
- add structured logging
- add explicit retry/backoff guidance for upstream API failures
- add Linux deployment docs
- add Twilio setup screenshots or exact console instructions

## 19. Short Instruction to a Future Builder LLM

If you are an LLM using this repo to rebuild the service:
- do not assume undocumented infrastructure exists
- do not invent missing secrets
- treat Twilio + OpenClaw + public ingress as mandatory external dependencies
- preserve the Twilio webhook contract exactly
- preserve per-call session isolation
- preserve graceful fallback behavior
- verify the rebuild with live or realistic end-to-end tests before declaring success
