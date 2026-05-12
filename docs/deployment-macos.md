# macOS Deployment Notes

The source environment used macOS `launchd` plus `cloudflared`.

## Included artifacts

See:
- `deploy/launchd/ai.loyd.voice-gateway.plist`
- `deploy/launchd/ai.loyd.voice-watchdog.plist`
- `deploy/launchd/ai.loyd.cloudflared-voice.plist`

These are copied from the source machine and may require path edits for another environment.

## Source host behavior

### App service
- launches `start_voice_gateway.sh`
- keeps the service alive
- writes stdout/stderr to the local `logs/` folder

### Watchdog service
- runs every 45 seconds
- checks app health and cloudflared process health
- sends Telegram alerts via OpenClaw CLI after repeated failures

### Tunnel service
- runs `cloudflared tunnel run loyd-voice`
- provides public ingress for Twilio webhooks and audio file playback

## Important path assumptions in current artifacts

The copied plist files assume paths like:
- `/Users/loyd/Projects/loyd-voice-gateway/...`
- `/Users/loyd/.cloudflared/...`
- `/opt/homebrew/bin/cloudflared`

Update those paths before using them on another host.

## Recommended for a fresh environment

If rebuilding on macOS:
1. clone repo into a stable path
2. create and populate `.env`
3. create `venv` and install dependencies
4. verify `./run.sh` works interactively
5. edit plist paths to match the new host
6. load the launch agents

Example load commands:

```bash
launchctl unload ~/Library/LaunchAgents/ai.loyd.voice-gateway.plist 2>/dev/null || true
launchctl load ~/Library/LaunchAgents/ai.loyd.voice-gateway.plist
```

Repeat similarly for watchdog and cloudflared.

## Caveat

A Linux or container deployment may be cleaner for long-term portability. The current macOS setup reflects the original working host, not necessarily the ideal future target.