# Environment Variables

Copy `.env.example` to `.env` and set values for your environment.

## Twilio

- `TWILIO_ACCOUNT_SID` — Twilio account SID for outbound REST API usage
- `TWILIO_AUTH_TOKEN` — used for webhook signature validation and Twilio REST auth
- `TWILIO_FROM_NUMBER` — Twilio number used for SMS/calls
- `ENFORCE_TWILIO_SIGNATURE` — `true` or `false`

## OpenClaw

- `OPENCLAW_GATEWAY_URL` — OpenAI-compatible chat completions endpoint
- `OPENCLAW_GATEWAY_TOKEN` — bearer token for the gateway
- `VOICE_AGENT_ID` — present in env template; currently not materially used by the primary request path
- `VOICE_MODEL_ID` — optional model override
- `VOICE_MAX_TOKENS` — response size cap
- `VOICE_SYSTEM_PROMPT` — optional custom system prompt for live voice calls

## TTS

- `VOICE_TTS_PROVIDER` — `twilio` or `azure`
- `TWILIO_TTS_VOICE` — Twilio voice name, e.g. `Polly.Matthew`
- `TWILIO_TTS_LANGUAGE` — e.g. `en-US`
- `AZURE_SPEECH_KEY` — Azure Speech key
- `AZURE_SPEECH_REGION` — Azure Speech region
- `AZURE_TTS_VOICE` — Azure neural voice name
- `AZURE_TTS_FORMAT` — Azure output format
- `VOICE_TTS_MAX_CHARS` — max chars spoken before compaction/truncation
- `PUBLIC_BASE_URL` — public HTTPS base URL Twilio can reach for `/audio/*`

## Azure Container Apps / FDPO audio storage

These are planned production settings for the Azure Container Apps FDPO target.
They are not fully implemented by the current app yet.

- `AUDIO_STORAGE_MODE` — expected production value: `blob-proxy`
- `AZURE_STORAGE_ACCOUNT_URL` — Blob service account URL, accessed privately by the app
- `AZURE_STORAGE_CONTAINER` — private container for generated Azure Speech MP3 files
- `VOICE_AUDIO_TTL_SECONDS` — expiration window for generated audio IDs/files

FDPO deployments must not use Blob SAS URLs or public Blob containers for Twilio
playback. The app should expose `GET /audio/{opaque-id}`, read private Blob
Storage with managed identity or service principal, and stream audio to Twilio.

## Outbound ops API

- `OUTBOUND_API_KEY` — bearer token required by `/ops/sms` and `/ops/call`

## Logging and files

- `VOICE_LOG_DIR` — location for call transcript markdown logs
- `VOICE_AUDIO_DIR` — location for generated MP3 files

## Call forwarding

- `CALL_FORWARD_TO` — destination number to forward calls to
- `CALL_FORWARD_DATES` — comma-separated list of `YYYY-MM-DD`
- `CALL_FORWARD_TZ` — timezone for evaluating forwarding dates

## Misc

- `MAX_ECHO_CHARS` — caps incoming recognized speech length sent into the conversation path
