#!/bin/bash
set -e
KEY=$(openssl rand -hex 24)
echo "$KEY" > /home/sorokin/stt_api_key && chmod 600 /home/sorokin/stt_api_key
docker rm -f stt >/dev/null 2>&1 || true
docker run -d --name stt --restart unless-stopped \
  --cpus=4 --memory=8g \
  -p 127.0.0.1:9000:9000 \
  -e ASR_ENGINE=faster_whisper -e ASR_MODEL=small -e ASR_COMPUTE_TYPE=int8 \
  -e ASR_WORKERS=2 -e ASR_TIMEOUT=60 -e ASR_API_KEY="$KEY" \
  -e OMP_NUM_THREADS=2 \
  -v stt-cache:/root/.cache/huggingface \
  onerahmet/openai-whisper-asr-webservice:latest
echo started, waiting for model download+warmup...
for i in $(seq 1 120); do
  S=$(curl -sm3 -o /dev/null -w '%{http_code}' http://127.0.0.1:9000/healthz || true)
  [ "$S" = 200 ] && break
  sleep 5
done
echo "healthz: $S"
docker logs stt 2>&1 | tail -3
