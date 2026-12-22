#!/bin/sh
# Build step for Render's free plan (native Python runtime, no Docker). Run from the repository root.
#
# Free plan = 512 MB, so this is the LEAN install: no PyTorch / YOLO (ultralytics) / sentence-transformers, and the
# headless OpenCV build (no system graphics libraries needed). It matches MODEL_ENABLED=false and AI_COPILOT_ENABLED=false.
# Then it builds the React app into frontend/dist, which the API serves from the same address.
set -eu

echo "== Python packages (lean)"
cd backend
grep -v -E '^[[:space:]]*(ultralytics|sentence-transformers)' requirements.txt \
  | sed -E 's/^([[:space:]]*)opencv-python([^-[:alnum:]]|$)/\1opencv-python-headless\2/' > /tmp/requirements.render.txt
sed -E 's/^opencv-python==/opencv-python-headless==/' constraints.txt > /tmp/constraints.render.txt
pip install --no-cache-dir -r /tmp/requirements.render.txt -c /tmp/constraints.render.txt
cd ..

echo "== Frontend"
NODE_MAJOR=22
if ! command -v npm >/dev/null 2>&1; then
  echo "npm not found on this build image; downloading Node $NODE_MAJOR"
  NODE_VER=$(curl -fsSL https://nodejs.org/dist/latest-v${NODE_MAJOR}.x/SHASUMS256.txt | grep -o 'node-v[0-9.]*-linux-x64.tar.xz' | head -1 | sed -E 's/node-(v[0-9.]+)-.*/\1/')
  curl -fsSL "https://nodejs.org/dist/${NODE_VER}/node-${NODE_VER}-linux-x64.tar.xz" | tar -xJ -C /tmp
  PATH="/tmp/node-${NODE_VER}-linux-x64/bin:$PATH"; export PATH
fi
node --version
cd frontend
npm ci --no-audit --no-fund
npm run build
test -f dist/index.html
echo "== Build finished"
