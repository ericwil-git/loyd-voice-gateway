# TWILIO_SETUP.md

## Purpose

This guide explains exactly how to connect a Twilio phone number to `loyd-voice-gateway`.

Use this after the app is already running and reachable over public HTTPS.

## What Twilio needs

Twilio must be able to reach these endpoints on your deployment:

- `POST /twilio/voice`
- `POST /twilio/gather`

If you use Azure TTS mode, Twilio must also be able to fetch:

- `GET /audio/{name}`

Example public base URL:

```text
https://voice.example.com
```

Then the main inbound webhook URL becomes:

```text
https://voice.example.com/twilio/voice
```

## Required Twilio-side assets

You need:

1. a Twilio account
2. a voice-capable Twilio phone number
3. the account credentials for this app:
   - `TWILIO_ACCOUNT_SID`
   - `TWILIO_AUTH_TOKEN`
4. the Twilio number stored in:
   - `TWILIO_FROM_NUMBER`

## Required app-side environment variables

At minimum, set these in `.env`:

```env
TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TWILIO_AUTH_TOKEN=your_twilio_auth_token
TWILIO_FROM_NUMBER=+18135551212
ENFORCE_TWILIO_SIGNATURE=true
PUBLIC_BASE_URL=https://voice.example.com
```

If using Twilio TTS:

```env
VOICE_TTS_PROVIDER=twilio
TWILIO_TTS_VOICE=Polly.Matthew
TWILIO_TTS_LANGUAGE=en-US
```

If using Azure TTS:

```env
VOICE_TTS_PROVIDER=azure
AZURE_SPEECH_KEY=...
AZURE_SPEECH_REGION=...
AZURE_TTS_VOICE=en-US-AndrewMultilingualNeural
AZURE_TTS_FORMAT=audio-24khz-48kbitrate-mono-mp3
PUBLIC_BASE_URL=https://voice.example.com
```

## Twilio Console setup

### Step 1: Buy or select a Twilio number

In the Twilio Console:

1. Go to **Phone Numbers**
2. Select an existing number or buy a new one
3. Confirm the number has **Voice** capability

### Step 2: Configure the incoming call webhook

For that phone number, find the **Voice Configuration** or **A call comes in** section.

Set:
- **Webhook / URL:** `https://<your-public-base-url>/twilio/voice`
- **Method:** `HTTP POST`

Example:

```text
https://voice.example.com/twilio/voice
```

This is the most important Twilio configuration for inbound calls.

### Step 3: Save the phone number configuration

Save the changes in the Twilio Console.

## Request flow after setup

Once configured, the flow is:

1. Caller dials the Twilio number
2. Twilio sends `POST /twilio/voice`
3. App returns TwiML with a speech `Gather`
4. Caller speaks
5. Twilio sends `POST /twilio/gather` with `SpeechResult`
6. App sends text to OpenClaw
7. App returns TwiML to speak the answer
8. Twilio asks for more speech and the loop continues

## Important behavior of `/twilio/gather`

You do **not** normally configure `/twilio/gather` directly in the Twilio Console.

Why:
- the app itself sets `action="/twilio/gather"` in the TwiML `Gather`
- Twilio follows that callback automatically during the live call

So in the console, the main thing you configure is:
- `/twilio/voice`

## Signature validation

The app validates Twilio signatures when:

```env
ENFORCE_TWILIO_SIGNATURE=true
```

This means:
- your public URL must match the real URL Twilio is calling
- reverse proxies/tunnels should preserve the effective scheme/host correctly
- `TWILIO_AUTH_TOKEN` must match the account used by the phone number

If signature validation fails, inbound calls will fail with 403.

For controlled local debugging only, you can temporarily disable validation:

```env
ENFORCE_TWILIO_SIGNATURE=false
```

Do not leave that off in production.

## Public HTTPS requirements

Twilio requires public HTTPS access to the webhook endpoints.

Your deployment must provide a stable external URL, for example via:
- Cloudflare Tunnel
- reverse proxy on a public server
- ngrok (for temporary testing)
- another HTTPS ingress solution

### Special requirement for Azure TTS mode

When `VOICE_TTS_PROVIDER=azure`, the app returns TwiML `<Play>` URLs that point to:

```text
https://<public-base-url>/audio/<generated-file>.mp3
```

Twilio must be able to fetch those files successfully.

So in Azure mode, it is not enough for only `/twilio/voice` to work — `/audio/*` must also be publicly reachable.

## Pre-flight checklist before testing calls

Before placing a real call, verify:

1. app is running
2. `GET /healthz` works locally
3. public HTTPS URL resolves correctly
4. `POST /twilio/voice` is reachable publicly
5. `TWILIO_ACCOUNT_SID` and `TWILIO_AUTH_TOKEN` are correct
6. `TWILIO_FROM_NUMBER` matches the configured Twilio number
7. `PUBLIC_BASE_URL` matches the real external URL
8. OpenClaw connectivity is working
9. if using Azure TTS, `/audio/*` is publicly reachable

## Suggested validation sequence

### 1. Local health check

```bash
curl http://127.0.0.1:8000/healthz
```

Expected shape:

```json
{"ok":true,"service":"loyd-voice-gateway","tts_provider":"twilio"}
```

### 2. Public webhook reachability

From a machine that can hit the public URL:

```bash
curl -i https://voice.example.com/healthz
```

If that fails, Twilio will fail too.

### 3. Place a real test call

Call the Twilio number and verify:
- greeting is spoken
- speech is accepted
- response comes back from OpenClaw
- multi-turn loop works

### 4. Test Azure TTS mode if enabled

If using Azure TTS, verify during a call that:
- Twilio successfully plays generated audio
- no 404 or inaccessible audio errors occur

## Common failure modes

### 1. Twilio gets 403 on inbound webhook

Likely causes:
- wrong `TWILIO_AUTH_TOKEN`
- `ENFORCE_TWILIO_SIGNATURE=true` with a mismatched URL
- proxy/tunnel changing host/scheme in a way the validator does not expect

### 2. Twilio number rings but no useful voice flow happens

Likely causes:
- webhook URL is wrong
- method is not `POST`
- app is not returning valid TwiML
- app is not actually reachable from the public internet

### 3. Greeting works but conversation fails after speech

Likely causes:
- OpenClaw gateway URL/token incorrect
- `/twilio/gather` callback failing
- exception during OpenClaw request

### 4. Azure mode greets/falls back strangely

Likely causes:
- Azure Speech credentials invalid
- `PUBLIC_BASE_URL` incorrect
- Twilio cannot fetch `/audio/...`
- generated audio file path not reachable

### 5. Outbound call or SMS endpoints fail

Likely causes:
- `OUTBOUND_API_KEY` missing or wrong
- `TWILIO_FROM_NUMBER` not configured
- Twilio account credentials incomplete or wrong

## Twilio console values summary

For a normal deployment, the key inbound setting is:

- **A call comes in** → `https://<public-base-url>/twilio/voice`
- **HTTP method** → `POST`

That is the single most important Twilio-side configuration.

## Recommended final verification

A Twilio setup is complete only when all of these are true:

1. the phone number is voice-capable
2. Twilio inbound voice webhook points to `/twilio/voice`
3. the app is publicly reachable over HTTPS
4. signature validation passes
5. a real test call completes at least one conversational turn
6. if Azure mode is enabled, Twilio can play `/audio/...` files
