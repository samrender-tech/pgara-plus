#!/usr/bin/env bash
# Run every unit, end-to-end and CLI test (about 1-3 minutes).
set -e
cd "$(dirname "$0")/.."
${PYTHON:-python3} -m unittest discover -v -s tests -t .
