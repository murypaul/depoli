#!/usr/bin/env bash
# Notes d'une version, tirées de CHANGELOG.md : outils/notes.sh [version, celle du code par défaut]
set -euo pipefail

racine=$(cd "$(dirname "$0")/.." && pwd)
version=${1:-$(sed -n "s/^__version__ = '\(.*\)'$/\1/p" "$racine/depoli/__init__.py")}
notes=$(awk -v titre="## [$version]" '
    index($0, titre) == 1 { dedans = 1; next }
    /^## / || /^\[[^]]*\]: / { dedans = 0 }
    dedans' "$racine/CHANGELOG.md")
[ -n "$notes" ] || { echo "Version absente de CHANGELOG.md : $version" >&2; exit 1; }
printf '%s\n' "$notes" | sed '/./,$!d'
