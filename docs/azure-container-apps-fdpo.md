# Azure Container Apps FDPO Deployment Plan

This document defines the target Azure deployment approach for `loyd-voice-gateway`
in an FDPO-constrained subscription.

The goal is to make the voice gateway production-ready for Azure Container Apps
while preserving the current Twilio webhook contract and enabling higher-quality
Azure Speech text-to-speech.

## Target outcome

Deploy the gateway as a containerized FastAPI service that can:

- receive inbound Twilio voice webhooks
- send caller utterances to an OpenClaw/Alfred-compatible chat completions endpoint
- generate spoken replies with Azure Speech
- let Twilio play those replies through app-proxied audio URLs
- expose authenticated outbound call/SMS operations for Alfred

## FDPO constraints

This architecture assumes FDPO policy restrictions, including:

- no storage account SAS tokens for audio playback
- no public Blob Storage access
- storage access through Private Endpoints
- app access to Azure resources through managed identity or service principal
- secrets managed outside source control

Prefer managed identity over service principal wherever possible.

## Recommended Azure architecture

```text
Twilio
  |
  | HTTPS webhooks and audio fetches
  v
Custom domain, for example voice.example.com
  |
  v
Azure Container Apps external ingress
  |
  v
FastAPI voice gateway
  |
  +--> OpenClaw/Alfred chat completions endpoint
  +--> Azure Speech REST API for TTS
  +--> Azure Blob Storage over Private Endpoint
  +--> Twilio REST API for outbound calls/SMS
  +--> Application Insights / Log Analytics
  +--> Key Vault over Private Endpoint, if required by policy
```

Recommended Azure resources:

- Azure Container Apps environment with VNet integration
- Azure Container App with external HTTPS ingress on port `8000`
- Azure Container Registry
- Azure Key Vault
- Azure Storage Account with public network access disabled
- Private Blob container for generated MP3 audio
- Storage Private Endpoint and private DNS zone
- Azure AI Speech resource
- Log Analytics workspace
- Application Insights
- User-assigned managed identity
- Optional Azure API Management for `/ops/*`

Use `minReplicas: 1` for the Container App to reduce cold-start risk during
phone calls.

## Audio playback design

Do not return Blob SAS URLs in TwiML.

Instead, generated audio must be fetched through the public app endpoint while
the app itself accesses Blob Storage privately.

```text
/twilio/gather
  -> call OpenClaw/Alfred
  -> call Azure Speech TTS
  -> upload MP3 to private Blob Storage through Private Endpoint
  -> return TwiML <Play>https://voice.example.com/audio/{opaque-id}</Play>

/audio/{opaque-id}
  -> validate opaque ID and expiration
  -> read MP3 from Blob Storage through Private Endpoint using managed identity
  -> stream audio/mpeg to Twilio
```

Requirements:

- `opaque-id` must be random, high-entropy, and not derived from the caller,
  phone number, call SID, or blob path.
- Audio IDs must expire.
- Expired audio should return `404` or `410`.
- Blob public access must remain disabled.
- Storage account public network access must remain disabled.
- The app identity needs only the minimal Blob data permissions required.
- Add lifecycle cleanup for old audio blobs.

This app-proxy model is less bandwidth-efficient than direct Blob playback, but
it is the correct FDPO-compatible choice because Twilio never receives direct
storage credentials or storage URLs.

## Containerization requirements

Add a Dockerfile before Azure deployment.

Recommended characteristics:

- Python slim base image
- install dependencies from `requirements.txt`
- run as non-root user
- expose port `8000`
- start with:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Add a `.dockerignore` that excludes:

- `.env`
- `venv/`
- `logs/`
- `.git/`
- Python cache directories

## Application changes required

Before deploying to Azure Container Apps, update the app to support:

1. Azure Container Apps runtime configuration through environment variables.
2. Twilio signature validation using `PUBLIC_BASE_URL` plus request path and
   query string, not the internal proxied request URL.
3. Azure Speech TTS output uploaded to private Blob Storage instead of local disk.
4. `/audio/{opaque-id}` streaming from Blob Storage through managed identity.
5. Expiration and cleanup for generated audio.
6. Structured JSON logging with sensitive values redacted.
7. Explicit timeouts and graceful fallbacks for:
   - OpenClaw/Alfred chat completions
   - Azure Speech
   - Blob Storage
   - Twilio REST API
8. Tests covering health, TwiML generation, signature validation, audio proxy
   behavior, and `/ops/*` authentication.

Keep Twilio `<Say>` available as an emergency fallback if Azure Speech or Blob
access fails.

## Configuration surface

Keep existing local `.env` development behavior, but production values should be
injected by Azure Container Apps and Key Vault.

Recommended production configuration:

```env
PUBLIC_BASE_URL=https://voice.example.com

TWILIO_ACCOUNT_SID=
TWILIO_AUTH_TOKEN=
TWILIO_FROM_NUMBER=
ENFORCE_TWILIO_SIGNATURE=true

OPENCLAW_GATEWAY_URL=
OPENCLAW_GATEWAY_TOKEN=
VOICE_MODEL_ID=
VOICE_MAX_TOKENS=256

VOICE_TTS_PROVIDER=azure
AZURE_SPEECH_REGION=
AZURE_SPEECH_KEY=
AZURE_TTS_VOICE=en-US-AndrewMultilingualNeural
AZURE_TTS_FORMAT=audio-24khz-48kbitrate-mono-mp3

AUDIO_STORAGE_MODE=blob-proxy
AZURE_STORAGE_ACCOUNT_URL=https://<account>.blob.core.windows.net
AZURE_STORAGE_CONTAINER=voice-audio
VOICE_AUDIO_TTL_SECONDS=7200

OUTBOUND_API_KEY=
LOG_LEVEL=INFO
```

If FDPO policy allows managed identity access to Azure Speech in the chosen
region and API mode, prefer that over `AZURE_SPEECH_KEY`. Otherwise, store the
Speech key in Key Vault and inject it as a Container Apps secret.

## Security boundaries

### Public Twilio webhooks

Public endpoints:

- `POST /twilio/voice`
- `POST /twilio/gather`
- `GET /audio/{opaque-id}`

Controls:

- HTTPS only
- Twilio signature validation for webhook POSTs
- opaque, expiring audio IDs
- no public storage URLs
- no raw exception details in TwiML responses
- redacted logging for phone numbers and transcripts

### Privileged outbound operations

Endpoints:

- `POST /ops/sms`
- `POST /ops/call`

These endpoints can contact real people and spend money. Treat them as
privileged operations.

MVP controls:

- strong bearer or HMAC authentication
- secret stored in Key Vault or Container Apps secret
- destination phone number validation
- optional destination allowlist
- per-identity rate limits
- audit logs for every attempt
- cost/budget alerts

Preferred later-state controls:

- place `/ops/*` behind Azure API Management
- validate Entra ID JWTs in APIM
- apply APIM throttling and request validation
- optionally split the app into:
  - public voice webhook app
  - restricted voice ops app

## Network and identity requirements

Container Apps should run in an environment integrated with a VNet that can
resolve and reach private endpoints.

Required private connectivity:

- Storage Account Blob Private Endpoint
- Key Vault Private Endpoint, if required by policy

Required identity/RBAC:

- Container App managed identity:
  - Storage Blob Data Contributor on the audio container or storage account
  - Key Vault Secrets User or equivalent scoped secret access
  - ACR pull permission if using identity-based image pulls

Storage Account settings:

- public network access disabled
- Blob public access disabled
- private endpoint enabled
- private DNS configured for Blob endpoint resolution
- lifecycle cleanup for generated audio

## Observability

Send Container Apps logs to Log Analytics and Application Insights.

Track:

- request count and latency by endpoint
- Twilio signature validation failures
- `/twilio/gather` latency
- OpenClaw/Alfred latency and failures
- Azure Speech latency and failures
- Blob upload/read failures
- `/audio/{opaque-id}` fetch failures
- outbound call/SMS attempts and rejects
- fallback path usage

Do not log:

- Twilio auth token
- OpenClaw/Alfred token
- Azure Speech key
- full phone numbers by default
- full call transcripts by default

## Deployment approach

Use Bicep or Terraform. For Azure-native deployment, Bicep is the default
recommendation.

Provision:

1. Resource group.
2. Log Analytics workspace.
3. Application Insights.
4. Azure Container Registry.
5. Azure Container Apps environment with VNet integration.
6. User-assigned managed identity.
7. Key Vault.
8. Storage Account with private Blob endpoint.
9. Private DNS zone for Blob Storage.
10. Private Blob container.
11. Azure AI Speech resource.
12. Container App with external ingress on port `8000`.
13. Custom domain and certificate.
14. Diagnostic settings and alerts.
15. RBAC assignments.

Use GitHub Actions with Azure OIDC:

1. Run tests.
2. Build the container image.
3. Push the image to ACR with an immutable Git SHA tag.
4. Deploy/update the Container App revision.
5. Smoke test `/healthz`.
6. Manually validate Twilio call flow.

Avoid long-lived Azure service principal passwords and publish profiles.

## Twilio configuration

After deployment and custom domain setup, configure the Twilio phone number:

```text
A call comes in:
POST https://voice.example.com/twilio/voice
```

The app returns the gather callback and audio playback URLs in TwiML.

Validation checklist:

1. `GET https://voice.example.com/healthz` succeeds.
2. Twilio webhook signature validation succeeds.
3. Inbound call receives the greeting.
4. Speech is captured by Twilio `Gather`.
5. OpenClaw/Alfred response is generated.
6. Azure Speech MP3 is generated.
7. MP3 is uploaded to private Blob Storage.
8. Twilio can fetch `GET /audio/{opaque-id}` from the app.
9. Expired audio IDs fail.
10. `/ops/call` and `/ops/sms` reject unauthenticated requests.

## Copilot implementation prompt

When using GitHub Copilot to implement this plan, use this prompt:

```text
Implement the Azure Container Apps FDPO deployment path described in
docs/azure-container-apps-fdpo.md. Do not use Blob SAS URLs. Use app-proxied
audio playback through /audio/{opaque-id}; the app should read private Blob
Storage through managed identity/private endpoint. Add container support,
Azure Blob-backed audio storage, Twilio signature validation using PUBLIC_BASE_URL,
structured logging, minimal tests, and IaC for Azure Container Apps with VNet
integration, Storage Private Endpoint, Key Vault, Azure Speech, ACR, App
Insights, and managed identity RBAC. Preserve the existing Twilio webhook
contract and keep Twilio <Say> as fallback if Azure Speech or Blob access fails.
```
