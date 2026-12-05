#!/usr/bin/env bash
# Crea/actualiza los labels de IA Relay en un repo. Uso: ./setup-labels.sh [owner/repo]
set -euo pipefail
REPO="${1:-$(gh repo view --json nameWithOwner -q .nameWithOwner)}"

create() { gh label create "$1" --repo "$REPO" --color "$2" --description "$3" --force; }

create "ai:plan"    "0e8a16" "IA Relay: pendiente de planificacion"
create "ai:planned" "1d76db" "IA Relay: plan publicado, listo para codificar"
create "ai:code"    "fbca04" "IA Relay: pendiente de implementacion"
create "ai:review"  "d93f0b" "IA Relay: pendiente de revision por IA"
create "ai:done"    "0e8a16" "IA Relay: completado"
create "ai:blocked" "b60205" "IA Relay: bloqueado, requiere humano"
echo "Labels creados en $REPO"
