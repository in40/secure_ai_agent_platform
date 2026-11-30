#!/bin/bash
# Сборка astra10 (патч Agent) из контекста crawler + flatten + теги
set -e
cd /home/sorokin/crawler/langflow-v2
docker build -f Dockerfile.astra -t pre-flat-astra10 . > /tmp/astra10.log 2>&1
bash flatten.sh pre-flat-astra10 aso9864/langflow-v2:1.0.29-astra10 >> /tmp/astra10.log 2>&1
docker rmi pre-flat-astra10 >/dev/null 2>&1 || true
echo A10_DONE >> /tmp/astra10.log
