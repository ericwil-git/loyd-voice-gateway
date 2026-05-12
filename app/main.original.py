import logging
import os
from typing import Dict

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from twilio.request_validator import RequestValidator
from twilio.twiml.voice_response import Gather, VoiceResponse

app = FastAPI()
log = logging.getLogger("loyd_voice_gateway")

TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
ENFORCE_TWILIO_SIGNATURE = os.getenv("ENFORCE_TWILIO_SIGNATURE", "true").lower() == "true"
MAX_ECHO_CHARS = int(os.getenv("MAX_ECHO_CHARS", "160"))


def _normalize_form(form_items) -> Dict[str, str]:
    normalized: Dict[str, str] = {}
    for k, v in form_items:
        normalized[k] = "" if v is None else str(v)
    return normalized


def _validate_twilio_signature(request: Request, form_data: Dict[str, str]) -> None:
    # Enforce signed webhook requests in production.
    if not ENFORCE_TWILIO_SIGNATURE:
        return

    if not TWILIO_AUTH_TOKEN:
        raise HTTPException(status_code=500, detail="TWILIO_AUTH_TOKEN is required when ENFORCE_TWILIO_SIGNATURE=true")

    signature = request.headers.get("X-Twilio-Signature", "")
    if not signature:
        raise HTTPException(status_code=403, detail="Missing X-Twilio-Signature")

    validator = RequestValidator(TWILIO_AUTH_TOKEN)
    valid = validator.validate(str(request.url), form_data, signature)
    if not valid:
        raise HTTPException(status_code=403, detail="Invalid Twilio signature")


def _new_gather() -> Gather:
    return Gather(
        input="speech",
        action="/twilio/gather",
        method="POST",
        speech_timeout="auto",
        timeout=5,
        language="en-US",
    )


@app.get("/healthz")
async def healthz():
    return JSONResponse({"ok": True, "service": "loyd-voice-gateway"})


@app.post("/twilio/voice")
async def voice(request: Request):
    form = _normalize_form((await request.form()).multi_items())
    _validate_twilio_signature(request, form)

    call_sid = form.get("CallSid", "unknown")
    log.info("Inbound call received call_sid=%s", call_sid)

    vr = VoiceResponse()
    gather = _new_gather()
    gather.say("Hi, this is Loyd Wilson. How can I help you today?")
    vr.append(gather)

    # Fallback if no speech captured.
    vr.say("Sorry, I did not catch that. Let's try again.")
    vr.redirect("/twilio/voice")
    return Response(str(vr), media_type="application/xml")


@app.post("/twilio/gather")
async def gather(request: Request):
    form = _normalize_form((await request.form()).multi_items())
    _validate_twilio_signature(request, form)

    speech = (form.get("SpeechResult", "") or "").strip()
    confidence = form.get("Confidence", "")
    call_sid = form.get("CallSid", "unknown")

    if speech:
        safe_speech = speech[:MAX_ECHO_CHARS]
        log.info("Speech captured call_sid=%s confidence=%s text_len=%d", call_sid, confidence, len(speech))
    else:
        safe_speech = ""
        log.info("No speech captured call_sid=%s", call_sid)

    vr = VoiceResponse()
    if safe_speech:
        vr.say(f"I heard: {safe_speech}")
    else:
        vr.say("I didn't catch that. Please try once more.")

    vr.redirect("/twilio/voice")
    return Response(str(vr), media_type="application/xml")
