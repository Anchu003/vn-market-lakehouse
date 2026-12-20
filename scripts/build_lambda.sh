#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
rm -rf build
mkdir -p build/lambda
pip install -r ingest/requirements-lambda.txt -t build/lambda --quiet
cp ingest/ingest.py build/lambda/
echo "Đã build vào build/lambda"