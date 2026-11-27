#!/usr/bin/env bash
# Like deploy_fixed.sh, but gunicorn runs with T threads.
#   ./deploy_fixed_threads.sh 1 8   -> version fixed1t8
set -euo pipefail
N="$1"; T="$2"
YAML="app-fixed-${N}-t${T}.yaml"
trap 'rm -f "$YAML"' EXIT
cat > "$YAML" <<EOT
runtime: python312
entrypoint: gunicorn -b :\$PORT --workers 1 --threads ${T} main:app
instance_class: B4
manual_scaling:
  instances: ${N}
handlers:
- url: /
  script: auto
env_variables:
  SEED_TOKEN: "change-me-seed-token"
EOT
gcloud app deploy "$YAML" --version "fixed${N}t${T}b4" --no-promote --quiet
