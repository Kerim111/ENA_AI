#!/usr/bin/env bash
# Run on a rented Linux GPU server (Ubuntu, NVIDIA). Installs everything, runs the benchmark,
# runs the automatic checks and packs the results into results-<date>.tar.gz to download.
#
#   bash cloud/run_benchmark.sh            # test split (needs eval/freeze.md = STATUS: FROZEN)
#   SPLIT=dev bash cloud/run_benchmark.sh  # dev split instead
#   SETUP_ONLY=1 bash cloud/run_benchmark.sh  # install + checks only (then run single dev cases by hand)
set -euo pipefail
cd "$(dirname "$0")/.."
SPLIT="${SPLIT:-test}"
REPEATS="${REPEATS:-T-002 T-004 T-008}"
# Must match the laptop models, or results are not comparable (see eval/freeze.md).
OLLAMA_VERSION_PIN=0.40.18
QWEN_DIGEST=500a1f067a9f
BGE_DIGEST=790764642607

log() { echo -e "\n=== $* ==="; }

log "1/6 system packages"
command -v curl >/dev/null || (apt-get update -qq && apt-get install -y -qq curl)
command -v zstd >/dev/null || (apt-get update -qq && apt-get install -y -qq zstd) || true
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader || echo "WARNING: no NVIDIA GPU found, this will be slow"

log "2/6 Ollama"
if ! ollama -v 2>/dev/null | grep -q "$OLLAMA_VERSION_PIN"; then
  curl -fsSL https://ollama.com/install.sh | OLLAMA_VERSION="$OLLAMA_VERSION_PIN" sh
fi
ollama -v | grep -q "$OLLAMA_VERSION_PIN" || { echo "ERROR: Ollama is not $OLLAMA_VERSION_PIN"; exit 1; }
if ! curl -s localhost:11434/api/version >/dev/null; then
  nohup ollama serve > ollama.log 2>&1 &
  for i in $(seq 1 60); do curl -s localhost:11434/api/version >/dev/null && break; sleep 1; done
fi
ollama pull qwen3:8b
ollama pull bge-m3
check() { ollama list | awk -v m="$1" '$1==m {print $2}' | grep -q "^$2" || { echo "ERROR: $1 digest is not $2 (different model build). Stop."; exit 1; }; }
check qwen3:8b "$QWEN_DIGEST"; check bge-m3:latest "$BGE_DIGEST"
echo "model digests match the laptop"

log "3/6 Python (uv)"
command -v uv >/dev/null || { curl -LsSf https://astral.sh/uv/install.sh | sh; export PATH="$HOME/.local/bin:$PATH"; }
uv sync -q

log "4/6 sanity check"
test -f data/index/CURRENT || { echo "ERROR: data/index missing; build the bundle with cloud/make_bundle.sh"; exit 1; }
uv run pytest -q 2>&1 | tail -1
if [ "${SETUP_ONLY:-0}" = 1 ]; then log "setup done (SETUP_ONLY=1)"; exit 0; fi

log "5/6 benchmark ($SPLIT)"
OUT="eval/runs/cloud-$SPLIT-$(date +%Y%m%d-%H%M)"
mkdir -p "$OUT"; cp COMMIT "$OUT/COMMIT" 2>/dev/null || echo "WARNING: no COMMIT file in bundle"
ARGS=(--split "$SPLIT" --out "$OUT")
[ "$SPLIT" = test ] && ARGS+=(--cases-dir eval/cases/test)
uv run python -u -m eval.harness.run "${ARGS[@]}" 2>&1 | tee "$OUT.log"
if [ "$SPLIT" = test ]; then  # frozen plan: repeats only for the optimized prompt, RAG off/on, 3 seeds
  uv run python -u -m eval.harness.run "${ARGS[@]}" --only $REPEATS --prompts optimized \
    --repeat-cases $REPEATS --repeats 3 2>&1 | tee -a "$OUT.log"
fi

log "6/6 automatic checks + chart"
uv run python -m eval.harness.autocheck "$OUT" | tail -40
uv run python -m eval.harness.chart "$OUT" "qwen3:8b, $SPLIT set" || true
nvidia-smi --query-gpu=name --format=csv,noheader > "$OUT/gpu.txt" 2>/dev/null || true
ollama -v > "$OUT/ollama-version.txt" 2>&1 || true
tar -czf "results-$(basename "$OUT").tar.gz" "$OUT" "$OUT.log"
log "DONE -> download results-$(basename "$OUT").tar.gz and put it in eval/runs/ on your Mac"
