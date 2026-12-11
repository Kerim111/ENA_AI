#!/usr/bin/env bash
# Run on your Mac: packs the committed code + the frozen search index into one file to upload.
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="${1:-$HOME/Desktop/eu-benchmark-bundle.tar.gz}"
if [ -n "$(git status --porcelain)" ]; then
  echo "ERROR: uncommitted changes. Commit the frozen state first, so the results can name their exact commit."; exit 1
fi
git rev-parse HEAD > COMMIT
git ls-files > /tmp/bundle-files.txt
printf "data/index\nCOMMIT\n" >> /tmp/bundle-files.txt
COPYFILE_DISABLE=1 tar --no-xattrs -czf "$OUT" -T /tmp/bundle-files.txt  # no macOS ._ metadata files
rm -f COMMIT
echo "Bundle: $OUT ($(du -h "$OUT" | cut -f1))"
echo "Upload it to the GPU server, then run:  mkdir -p bench && tar -xzf eu-benchmark-bundle.tar.gz -C bench && bash bench/cloud/run_benchmark.sh"
