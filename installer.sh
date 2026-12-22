#!/usr/bin/env bash
# Installe ou met à jour Dépoli pour l'utilisateur courant, sans droits d'administration.
#   ./installer.sh            installe la version commitée du dépôt
#   ./installer.sh --retirer  retire tout ce que ce script a posé
# Ne change pas la visionneuse par défaut.
set -euo pipefail

ici=$(cd "$(dirname "$0")" && pwd)
app=${DEPOLI_APP:-/mnt/ssd1/app/DEPOLI}
donnees=${XDG_DATA_HOME:-$HOME/.local/share}
commande=$HOME/.local/bin/depoli
lanceur=$donnees/applications/depoli.desktop
icones=$donnees/icons/hicolor
marque=.installe-par-depoli

rafraichir() {
    update-desktop-database -q "$donnees/applications" 2>/dev/null || true
    # seulement si un cache existe : en créer un masquerait les icônes ajoutées ensuite
    [ ! -e "$icones/icon-theme.cache" ] || gtk-update-icon-cache -qtf "$icones" 2>/dev/null || true
}

if [ -e "$app" ] && [ ! -e "$app/$marque" ]; then
    echo "Dossier déjà présent, non créé par ce script : $app" >&2
    exit 1
fi

if [ "${1:-}" = --retirer ]; then
    rm -rf "$app"
    rm -f "$commande" "$lanceur" "$icones"/*/apps/depoli.svg
    rafraichir
    echo "Dépoli retiré."
    exit 0
fi

command -v gcc >/dev/null || { echo "gcc manque : sudo apt install gcc" >&2; exit 1; }
python=$(command -v python3.12 || command -v python3)

mkdir -p "$app" && touch "$app/$marque"
[ -x "$app/venv/bin/python" ] || "$python" -m venv "$app/venv"
"$app/venv/bin/pip" install -q --disable-pip-version-check -r "$ici/dependances.txt"

neuf=$(mktemp -d "$app/neuf.XXXX")
trap 'rm -rf "$neuf"' EXIT
git -C "$ici" archive HEAD depoli icones LICENSE | tar -x -C "$neuf"
(cd "$neuf" && "$app/venv/bin/python" -m depoli.compiler >/dev/null)
git -C "$ici" log -1 --format='%h %cs' > "$neuf/VERSION"
rm -rf "$app/code" && mv "$neuf" "$app/code"
chmod 755 "$app/code"

mkdir -p "$(dirname "$commande")" "$(dirname "$lanceur")"
cat > "$commande" <<FIN
#!/bin/sh
PYTHONPATH="$app/code" exec "$app/venv/bin/python" -m depoli "\$@"
FIN
chmod 755 "$commande"
for t in 16 24 32 48 256; do
    mkdir -p "$icones/${t}x$t/apps"
    cp "$app/code/icones/depoli-$t.svg" "$icones/${t}x$t/apps/depoli.svg"
done
cat > "$lanceur" <<FIN
[Desktop Entry]
Type=Application
Name=Dépoli
GenericName=Visionneuse d'images
Exec="$commande" %f
Icon=depoli
Terminal=false
Categories=Graphics;Viewer;
MimeType=image/tiff;image/jpeg;image/png;
StartupWMClass=depoli
FIN
desktop-file-validate "$lanceur"
rafraichir
echo "Dépoli $(cat "$app/code/VERSION") installé dans $app"
