#!/bin/bash
cd "$(dirname "$0")/.."
exec python3 src/eianun_recut/cli.py review "$@"
