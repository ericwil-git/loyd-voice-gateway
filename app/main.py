import logging
import os
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()  # loads .env from the project root

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel
from twilio.request_validator import RequestValidator
from twilio.rest import Client as TwilioClient
from twilio.twiml.voice_response import Gather, VoiceResponse

LOG_BASE_DIR = os.path.expanduser(os.getenv("VOICE_LOG_DIR", "~/Projects/loyd-voice-gateway/logs/voice-calls"))
AUDIO_DIR = os.path.expanduser(os.getenv("VOICE_AUDIO_DIR", "~/Projects/loyd-voice-gateway/logs/voice-audio"))

app = FastAPI()
log = logging.getLogger("loyd_voice_gateway")

TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
TWILIO_FROM_NUMBER = os.getenv("TWILIO_FROM_NUMBER", "")
OUTBOUND_API_KEY = os.getenv("OUTBOUND_API_KEY", "")
ENFORCE_TWILIO_SIGNATURE = os.getenv("ENFORCE_TWILIO_SIGNATURE", "true").lower() == "true"
MAX_ECHO_CHARS = int(os.getenv("MAX_ECHO_CHARS", "160"))

VOICE_TTS_PROVIDER = os.getenv("VOICE_TTS_PROVIDER", "twilio").strip().lower()  # twilio|azure
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").strip()

TWILIO_TTS_VOICE = os.getenv("TWILIO_TTS_VOICE", "Polly.Matthew")
TWILIO_TTS_LANGUAGE = os.getenv("TWILIO_TTS_LANGUAGE", "en-US")

AZURE_SPEECH_KEY = os.getenv("AZURE_SPEECH_KEY", "")
AZURE_SPEECH_REGION = os.getenv("AZURE_SPEECH_REGION", "")
AZURE_TTS_VOICE = os.getenv("AZURE_TTS_VOICE", "en-US-AndrewMultilingualNeural")
AZURE_TTS_FORMAT = os.getenv("AZURE_TTS_FORMAT", "audio-24khz-48kbitrate-mono-mp3")
VOICE_TTS_MAX_CHARS = int(os.getenv("VOICE_TTS_MAX_CHARS", "320"))

# OpenClaw / Loyd gateway configuration
OPENCLAW_GATEWAY_URL = os.getenv("OPENCLAW_GATEWAY_URL", "http://127.0.0.1:18789/v1/chat/completions")
OPENCLAW_GATEWAY_TOKEN = os.getenv("OPENCLAW_GATEWAY_TOKEN", "")
VOICE_AGENT_ID = os.getenv("VOICE_AGENT_ID", "agent:main:main")
VOICE_MODEL_ID = os.getenv("VOICE_MODEL_ID", "")  # optional override
VOICE_MAX_TOKENS = int(os.getenv("VOICE_MAX_TOKENS", "160"))
VOICE_SYSTEM_PROMPT = os.getenv(
    "VOICE_SYSTEM_PROMPT",
    "You are on a live phone call. Respond conversationally in 1-2 short sentences unless asked for detail.",
).strip()

# Temporary inbound call forwarding controls
CALL_FORWARD_TO = os.getenv("CALL_FORWARD_TO", "").strip()
CALL_FORWARD_DATES = os.getenv("CALL_FORWARD_DATES", "").strip()  # comma-separated YYYY-MM-DD
CALL_FORWARD_TZ = os.getenv("CALL_FORWARD_TZ", "America/Los_Angeles").strip() or "America/Los_Angeles"


def _log_call_turn(session_id: str, role: str, text: str) -> None:
    try:
        os.makedirs(LOG_BASE_DIR, exist_ok=True)
        path = os.path.join(LOG_BASE_DIR, f"{session_id}.md")
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"\n## {role}\n\n{text}\n")
    except Exception as e:  # noqa: BLE001
        log.error("Failed to write voice log for %s: %s", session_id, e)


def _sanitize_for_ssml(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def _public_base_from_request(request: Request) -> str:
    if PUBLIC_BASE_URL:
        return PUBLIC_BASE_URL.rstrip("/")
    scheme = request.headers.get("x-forwarded-proto", request.url.scheme)
    host = request.headers.get("x-forwarded-host", request.headers.get("host", request.url.netloc))
    return f"{scheme}://{host}".rstrip("/")


def _compact_for_voice(text: str) -> str:
    t = " ".join(text.replace("\n", " ").split())
    if len(t) <= VOICE_TTS_MAX_CHARS:
        return t
    cut = t[:VOICE_TTS_MAX_CHARS]
    for sep in [". ", "? ", "! ", "; "]:
        i = cut.rfind(sep)
        if i > 120:
            return cut[: i + 1]
    return cut.rstrip() + "…"


def _forwarding_active_today() -> bool:
    if not CALL_FORWARD_TO or not CALL_FORWARD_DATES:
        return False

    try:
        tz = ZoneInfo(CALL_FORWARD_TZ)
    except Exception:  # noqa: BLE001
        tz = ZoneInfo("America/Los_Angeles")

    today = datetime.now(tz).date().isoformat()
    allowed_dates = {d.strip() for d in CALL_FORWARD_DATES.split(",") if d.strip()}
    return today in allowed_dates


async def _azure_tts_to_file(text: str, session_id: str) -> str:
    if not AZURE_SPEECH_KEY or not AZURE_SPEECH_REGION:
        raise RuntimeError("AZURE_SPEECH_KEY / AZURE_SPEECH_REGION not configured")

    os.makedirs(AUDIO_DIR, exist_ok=True)
    out_name = f"{session_id}-{uuid.uuid4().hex}.mp3"
    out_path = Path(AUDIO_DIR) / out_name

    ssml_text = _sanitize_for_ssml(_compact_for_voice(text))
    ssml = (
        f"<speak version='1.0' xml:lang='en-US'>"
        f"<voice name='{AZURE_TTS_VOICE}'>"
        f"<prosody rate='0%' pitch='0%'>"
        f"{ssml_text}"
        f"</prosody></voice></speak>"
    )

    url = f"https://{AZURE_SPEECH_REGION}.tts.speech.microsoft.com/cognitiveservices/v1"
    headers = {
        "Ocp-Apim-Subscription-Key": AZURE_SPEECH_KEY,
        "Content-Type": "application/ssml+xml",
        "X-Microsoft-OutputFormat": AZURE_TTS_FORMAT,
        "User-Agent": "loyd-voice-gateway",
    }

    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.post(url, content=ssml.encode("utf-8"), headers=headers)
    resp.raise_for_status()
    out_path.write_bytes(resp.content)
    return out_name


async def call_openclaw(session_id: str, user_text: str) -> str:
    if not OPENCLAW_GATEWAY_TOKEN:
        log.warning("OPENCLAW_GATEWAY_TOKEN not set; falling back to echo behavior")
        _log_call_turn(session_id, "user", user_text)
        return f"You said: {user_text}"

    headers = {
        "Authorization": f"Bearer {OPENCLAW_GATEWAY_TOKEN}",
        "Content-Type": "application/json",
        "x-openclaw-agent-id": "main",
        "x-openclaw-session-key": f"voice:{session_id}",
    }

    messages = []
    if VOICE_SYSTEM_PROMPT:
        messages.append({"role": "system", "content": VOICE_SYSTEM_PROMPT})
    messages.append({"role": "user", "content": user_text})

    payload = {
        "model": VOICE_MODEL_ID or "openclaw",
        "messages": messages,
        "user": f"voice:{session_id}",
    }
    if VOICE_MAX_TOKENS:
        payload["max_tokens"] = VOICE_MAX_TOKENS

    _log_call_turn(session_id, "user", user_text)

    try:
        async with httpx.AsyncClient(timeout=45) as client:
            resp = await client.post(OPENCLAW_GATEWAY_URL, json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()
        reply = str(data["choices"][0]["message"]["content"]).strip()
    except Exception as e:  # noqa: BLE001
        log.error("Error calling OpenClaw gateway: %s", e)
        _log_call_turn(session_id, "assistant", "<error: could not reach brain>")
        return "I'm having trouble reaching my brain right now. Please try again in a moment."

    if not reply or reply.lower() == "no response from openclaw.":
        reply = "Got it. I can do that. What voice style should we try next?"

    _log_call_turn(session_id, "assistant", reply)
    return reply


def _normalize_form(form_items) -> Dict[str, str]:
    normalized: Dict[str, str] = {}
    for k, v in form_items:
        normalized[k] = "" if v is None else str(v)
    return normalized


def _validate_twilio_signature(request: Request, form_data: Dict[str, str]) -> None:
    if not ENFORCE_TWILIO_SIGNATURE:
        return
    if not TWILIO_AUTH_TOKEN:
        raise HTTPException(status_code=500, detail="TWILIO_AUTH_TOKEN is required when ENFORCE_TWILIO_SIGNATURE=true")

    signature = request.headers.get("X-Twilio-Signature", "")
    if not signature:
        raise HTTPException(status_code=403, detail="Missing X-Twilio-Signature")

    validator = RequestValidator(TWILIO_AUTH_TOKEN)
    if not validator.validate(str(request.url), form_data, signature):
        raise HTTPException(status_code=403, detail="Invalid Twilio signature")


def _new_gather() -> Gather:
    return Gather(
        input="speech",
        action="/twilio/gather",
        method="POST",
        speech_timeout="auto",
        timeout=5,
        language=TWILIO_TTS_LANGUAGE,
        action_on_empty_result=True,
    )


def _require_outbound_auth(authorization: Optional[str]) -> None:
    if not OUTBOUND_API_KEY:
        raise HTTPException(status_code=500, detail="OUTBOUND_API_KEY not configured")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    if token != OUTBOUND_API_KEY:
        raise HTTPException(status_code=403, detail="Invalid token")


def _twilio_client() -> TwilioClient:
    if not TWILIO_ACCOUNT_SID or not TWILIO_AUTH_TOKEN:
        raise HTTPException(status_code=500, detail="Twilio account credentials missing")
    return TwilioClient(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)


class SmsRequest(BaseModel):
    to: str
    body: str


class CallRequest(BaseModel):
    to: str
    # optional: spoken message; defaults to a short assistant intro
    message: Optional[str] = None


async def _speak(vr_or_gather, text: str, request: Request, session_id: str) -> None:
    if VOICE_TTS_PROVIDER == "azure":
        try:
            file_name = await _azure_tts_to_file(text, session_id=session_id)
            base = _public_base_from_request(request)
            vr_or_gather.play(f"{base}/audio/{file_name}")
            return
        except Exception as e:  # noqa: BLE001
            log.error("Azure TTS failed; falling back to Twilio Say: %s", e)

    vr_or_gather.say(_compact_for_voice(text), voice=TWILIO_TTS_VOICE, language=TWILIO_TTS_LANGUAGE)


@app.get("/healthz")
async def healthz():
    return JSONResponse({"ok": True, "service": "loyd-voice-gateway", "tts_provider": VOICE_TTS_PROVIDER})


@app.get("/audio/{name}")
async def audio(name: str):
    if not re.fullmatch(r"[A-Za-z0-9._-]+", name):
        raise HTTPException(status_code=400, detail="invalid file name")
    path = Path(AUDIO_DIR) / name
    if not path.exists():
        raise HTTPException(status_code=404, detail="not found")
    return FileResponse(path, media_type="audio/mpeg")


@app.post("/ops/sms")
async def ops_sms(payload: SmsRequest, authorization: Optional[str] = Header(default=None)):
    _require_outbound_auth(authorization)
    if not TWILIO_FROM_NUMBER:
        raise HTTPException(status_code=500, detail="TWILIO_FROM_NUMBER not configured")

    try:
        client = _twilio_client()
        msg = client.messages.create(
            from_=TWILIO_FROM_NUMBER,
            to=payload.to,
            body=payload.body,
        )
        return JSONResponse({"ok": True, "sid": msg.sid, "status": msg.status})
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"sms send failed: {e}")


@app.post("/ops/call")
async def ops_call(payload: CallRequest, authorization: Optional[str] = Header(default=None)):
    _require_outbound_auth(authorization)
    if not TWILIO_FROM_NUMBER:
        raise HTTPException(status_code=500, detail="TWILIO_FROM_NUMBER not configured")

    call_message = _compact_for_voice((payload.message or "Hi, this is Loyd calling with a quick update.").strip())
    twiml = VoiceResponse()
    twiml.say(call_message, voice=TWILIO_TTS_VOICE, language=TWILIO_TTS_LANGUAGE)

    try:
        client = _twilio_client()
        call = client.calls.create(
            from_=TWILIO_FROM_NUMBER,
            to=payload.to,
            twiml=str(twiml),
        )
        return JSONResponse({"ok": True, "sid": call.sid, "status": call.status})
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"call create failed: {e}")


@app.post("/twilio/voice")
async def voice(request: Request):
    form = _normalize_form((await request.form()).multi_items())
    _validate_twilio_signature(request, form)

    call_sid = form.get("CallSid", "unknown")
    log.info("Inbound call received call_sid=%s", call_sid)

    vr = VoiceResponse()

    if _forwarding_active_today():
        incoming_from = form.get("From", "").strip() or None
        incoming_to = form.get("To", "").strip() or None
        caller_id = incoming_from or incoming_to or TWILIO_FROM_NUMBER or None

        log.info(
            "Forwarding active for call_sid=%s to=%s caller_id=%s",
            call_sid,
            CALL_FORWARD_TO,
            caller_id,
        )
        vr.say("Please hold while we connect your call.", voice=TWILIO_TTS_VOICE, language=TWILIO_TTS_LANGUAGE)
        vr.dial(CALL_FORWARD_TO, caller_id=caller_id, timeout=25)
        return Response(str(vr), media_type="application/xml")

    gather = _new_gather()
    await _speak(gather, "Hi, this is Loyd Wilson. How can I help you today?", request, call_sid)
    vr.append(gather)

    await _speak(vr, "Sorry, I did not catch that. Let's try again.", request, call_sid)
    vr.redirect("/twilio/voice")
    return Response(str(vr), media_type="application/xml")


@app.post("/twilio/gather")
async def gather(request: Request):
    form = _normalize_form((await request.form()).multi_items())
    _validate_twilio_signature(request, form)

    speech = (form.get("SpeechResult", "") or "").strip()
    call_sid = form.get("CallSid", "unknown")

    if speech:
        safe_speech = speech[:MAX_ECHO_CHARS]
        log.info("Speech captured call_sid=%s text_len=%d", call_sid, len(speech))
    else:
        safe_speech = ""
        log.info("No speech captured call_sid=%s", call_sid)

    vr = VoiceResponse()
    if safe_speech:
        reply_text = await call_openclaw(session_id=call_sid, user_text=safe_speech)
        await _speak(vr, reply_text, request, call_sid)
    else:
        await _speak(vr, "I didn't catch that. Please try once more.", request, call_sid)

    followup = _new_gather()
    await _speak(followup, "What else can I help you with?", request, call_sid)
    vr.append(followup)

    await _speak(vr, "I didn't catch that. Let's try again.", request, call_sid)
    vr.redirect("/twilio/gather")
    return Response(str(vr), media_type="application/xml")
