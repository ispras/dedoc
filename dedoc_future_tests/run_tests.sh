#!/bin/bash
# Run the dedoc_future test suite (unit + integration) with the project venv.
set -e
cd "$(dirname "$0")/.."
exec .venv/bin/python -m unittest discover -v -s dedoc_future_tests -p '*.py'
