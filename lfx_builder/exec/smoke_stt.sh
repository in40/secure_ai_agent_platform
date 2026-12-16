#!/bin/bash
# Смоук: edge-tts (русская речь) -> /v1/audio/transcriptions
set -e
python3 -m pip install --user --quiet edge-tts 2>&1 | tail -1
python3 - <<'PY'
import asyncio, edge_tts
async def main():
    tts = edge_tts.Communicate("Сколько комиссия за перевод денег на счёт в другой банк по номеру телефона", "ru-RU-SvetlanaNeural")
    await tts.save("/tmp/smoke.mp3")
asyncio.run(main())
PY
ls -la /tmp/smoke.mp3
K=$(cat /home/sorokin/stt_api_key)
time curl -sm60 -X POST http://127.0.0.1:9000/v1/audio/transcriptions \
  -H "Authorization: Bearer $K" \
  -F "file=@/tmp/smoke.mp3" -F "model=small" -F "language=ru" -F "response_format=json"
echo
