#!/usr/bin/env bash
# Starts the default serving stack and waits until both servers answer:
#   Arctic-Text2SQL-R1-7B writer  GPU0 :8000  "arctic"
#   Qwen2.5-Coder-3B + LoRA       GPU1 :8001  "reviser"
# Both with CUDA graphs (EAGER=1 to disable). The runners' defaults match this
# stack, so afterwards e.g. `uv run python scripts/run_bird_dev.py` needs no flags.
#
# The reviser adapter depends on the benchmark (no single adapter wins both).
# Download both with: uv run hf download Netra-Lab/Netra-Text2SQL-Reviser --local-dir reviser
#   BENCH=bird | spider2 (default)  -> reviser/bird             (BIRD train only)
#   BENCH=spider1                   -> reviser/bird-spider1     (BIRD+Spider1)
# ADAPTER=<dir> overrides.
#
# Sustained sampling keeps both GPUs near full load. If a card runs hot, cap
# its power first, e.g.: sudo nvidia-smi -i 1 -pl 200
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p logs

case "${BENCH:-bird}" in
  bird|spider2) DEFAULT_ADAPTER=reviser/bird ;;
  spider1)      DEFAULT_ADAPTER=reviser/bird-spider1 ;;
  *) echo "BENCH must be bird, spider2 or spider1" >&2; exit 1 ;;
esac
ADAPTER="${ADAPTER:-$DEFAULT_ADAPTER}"

[ -f "$ADAPTER/adapter_config.json" ] || { echo "no adapter at $ADAPTER (see header)" >&2; exit 1; }

up() { [ "$(curl -s -o /dev/null -w '%{http_code}' "localhost:$1/v1/models")" = 200 ]; }
for port in 8000 8001; do
  up "$port" && { echo "port $port already serving; stop it first" >&2; exit 1; }
done

(GPU=0 PORT=8000 setsid nohup scripts/serve_arctic.sh > logs/serve_arctic.log 2>&1 &)
(GPU=1 PORT=8001 ADAPTER="$ADAPTER" setsid nohup scripts/serve_reviser_sft.sh \
  > logs/serve_reviser.log 2>&1 &)
echo "starting arctic (GPU0:8000) and reviser $ADAPTER (GPU1:8001)..."
for _ in $(seq 1 120); do
  up 8000 && up 8001 && { echo "stack up"; exit 0; }
  sleep 5
done
echo "stack did not come up in 10 min; see logs/serve_arctic.log, logs/serve_reviser.log" >&2
exit 1
