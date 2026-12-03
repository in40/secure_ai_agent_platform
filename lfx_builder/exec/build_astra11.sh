#!/bin/bash
# Сборка astra11 (CIB-компоненты + SS observability) + flatten
set -e
cd /home/sorokin/crawler/langflow-v2
docker build -f Dockerfile.astra -t pre-flat-astra11 . > /tmp/astra11.log 2>&1
bash flatten.sh pre-flat-astra11 aso9864/langflow-v2:1.0.29-astra11 >> /tmp/astra11.log 2>&1
docker rmi pre-flat-astra11 >/dev/null 2>&1 || true
echo A11_DONE >> /tmp/astra11.log
