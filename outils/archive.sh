#!/usr/bin/env bash
# Fabrique l'archive à joindre à une version GitHub (étiquette v<version>). Ne publie rien.
#   outils/archive.sh [dossier de sortie, build/ par défaut]
# Depuis un clone git : la version commitée. Deux fabrications du même contenu sont identiques.
set -euo pipefail

racine=$(cd "$(dirname "$0")/.." && pwd)
sortie=${1:-$racine/build}
contenu=(depoli docs installer.sh dependances.txt pyproject.toml LICENSE README.md CHANGELOG.md)

if [ -e "$racine/.git" ]; then
    annonce=$(git -C "$racine" show HEAD:depoli/__init__.py)
else
    annonce=$(cat "$racine/depoli/__init__.py")
fi
version=$(sed -n "s/^__version__ = '\(.*\)'$/\1/p" <<<"$annonce")
[ -n "$version" ] || { echo "Version illisible" >&2; exit 1; }
nom=depoli-$version

mkdir -p "$sortie"
if [ -e "$racine/.git" ]; then
    git -C "$racine" archive --format=tar --prefix="$nom/" HEAD "${contenu[@]}"
else
    tar -C "$racine" --sort=name --format=gnu --mtime='2000-01-01 00:00:00Z' --owner=0 --group=0 --numeric-owner \
        --mode='u+rwX,go+rX,go-w' --exclude=__pycache__ --exclude='*.so' --transform="s,^,$nom/,S" \
        -cf - "${contenu[@]}"
fi | gzip -n -9 > "$sortie/$nom.tar.gz"
cd "$sortie"
sha256sum "$nom.tar.gz"
echo "Étiquette : v$version"
