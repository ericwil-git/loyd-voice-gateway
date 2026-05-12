# Rebuild Checklist

Use this when rebuilding `loyd-voice-gateway` in another environment.

## 1. Prerequisites

- Python 3.11+ recommended
- Twilio account + phone number
- OpenClaw gateway URL + token
- Public HTTPS ingress
- Optional Azure Speech resource

For Azure Container Apps deployments in FDPO environments, also review
`docs/azure-container-apps-fdpo.md` before implementation. That deployment path
requires Private Endpoints and managed identity/service-principal access instead
of Blob SAS URLs.

## 2. Clone repo

```bash
git clone https://github.com/Loyd-ai-Wilson/loyd-voice-gateway.git
cd loyd-voice-gateway
```

## 3. Create environment

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## 4. Configure `.env`

```bash
cp .env.example .env
```

Fill in:
- Twilio credentials
- OpenClaw gateway URL/token
- `PUBLIC_BASE_URL`
- Azure Speech settings if using Azure TTS

## 5. Start the app

```bash
./run.sh
```

## 6. Test locally

```bash
curl http://127.0.0.1:8000/healthz
```

## 7. Expose it publicly

Twilio must reach:
- `POST /twilio/voice`
- `POST /twilio/gather`

If using Azure TTS, Twilio must also reach:
- `GET /audio/{name}`

## 8. Configure Twilio

Set the voice webhook for the Twilio number to:

```text
https://<public-base-url>/twilio/voice
```

Method:
- `POST`

## 9. Validate call flow

- Place a call to the Twilio number
- Confirm greeting plays
- Speak a short phrase
- Confirm response comes back from OpenClaw
- Confirm multi-turn loop works

## 10. Optional production hardening

- add process supervision (systemd, launchd, Docker, etc.)
- add HTTPS ingress
- add secrets management
- add monitoring/alerts
- add automated tests

For the Azure Container Apps target, production hardening includes
containerization, Key Vault-backed secrets, VNet-integrated Container Apps,
private Blob Storage access, app-proxied Azure Speech audio playback, structured
logging, and IaC-managed Azure resources.
