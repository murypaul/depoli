#!/usr/bin/env bash
# Installe ou met à jour Dépoli pour l'utilisateur courant, sans droits d'administration.
#   ./installer.sh             installe ou met à jour
#   ./installer.sh --retirer   liste ce qui a été posé, sans rien supprimer
# Dossier : DEPOLI_APP, sinon celui de l'installation en place, sinon ~/.local/share/depoli.
# Ne change pas les associations choisies par l'opérateur ; un type sans choix peut passer à Dépoli.
# Ne supprime aucun dossier.
#
# Dossier d'installation : versions/<n>/ (code/, env), environnements/ (Python et dépendances,
# partagé tant qu'elles ne changent pas), courante -> versions/<n>. La nouvelle version est
# construite et essayée à côté, puis « courante » bascule d'un seul renommage.
set -euo pipefail

echec() { printf '%b\n' "$*" >&2; exit 1; }

retirer=
for option in "$@"; do
    case $option in
        --retirer) retirer=1 ;;
        *) echec "Option inconnue : $option" ;;
    esac
done

ici=$(cd "$(dirname "$0")" && pwd)
: "${HOME:?}"
donnees=${XDG_DATA_HOME:-$HOME/.local/share}
commande=$HOME/.local/bin/depoli
lanceur=$donnees/applications/depoli.desktop
icones=$donnees/icons/hicolor
marque=.installe-par-depoli

# dossier de l'installation que la commande en place lance
posee=
if [ -e "$commande" ] || [ -L "$commande" ]; then
    posee=$(sed -n 's/^# depoli-app=//p' "$commande" 2>/dev/null | head -n 1) || true
    # forme des premières installations
    [ -n "$posee" ] || posee=$(sed -n 's|^PYTHONPATH="\(.*\)/code" exec ".*/venv/bin/python" -m depoli .*|\1|p' \
        "$commande" 2>/dev/null | head -n 1) || true
    [ -n "$posee" ] || echec "Commande déjà présente, non posée par ce script : $commande"
fi

app=${DEPOLI_APP:-}
if [ -z "$app" ]; then
    if [ -n "$posee" ] && [ -e "$posee/$marque" ]; then app=$posee; else app=$donnees/depoli; fi
fi
app=$(realpath -m -- "$app")
case $app in
    / | "$(realpath -m -- "$HOME")" | *:* | *$'\n'*) echec "Dossier d'installation refusé : $app" ;;
esac
if [ -e "$app" ] && [ ! -e "$app/$marque" ]; then
    { [ -d "$app" ] && [ -z "$(ls -A "$app")" ]; } || echec "Dossier déjà présent, non créé par ce script : $app"
fi
[ -z "$posee" ] || posee=$(realpath -m -- "$posee")

if [ -n "$retirer" ]; then
    [ -e "$app/$marque" ] || echec "Aucune installation dans $app"
    echo "Rien n'est supprimé par ce script. À effacer pour retirer Dépoli :"
    liste=("$app")
    if [ "$posee" = "$app" ]; then
        liste+=("$commande" "$lanceur" "$icones"/*/apps/depoli.svg)
    fi
    liste+=("${XDG_STATE_HOME:-$HOME/.local/state}/depoli")
    for chemin in "${liste[@]}"; do
        [ ! -e "$chemin" ] || echo "  $chemin"
    done
    echo "Préférences, à effacer seulement pour repartir de zéro : ${XDG_CONFIG_HOME:-$HOME/.config}/depoli"
    exit 0
fi

# ce qui manque, avant de toucher à quoi que ce soit
python=
for nom in python3 python3.14 python3.13 python3.12; do
    chemin=$(command -v "$nom") || continue
    if "$chemin" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; then
        python=$chemin
        break
    fi
done
manque=()
if [ -z "$python" ]; then
    manque+=(python3.12 python3.12-venv)
elif ! "$python" -c 'import venv, ensurepip' 2>/dev/null; then
    manque+=("python$("$python" -c 'import sys; print("%d.%d" % sys.version_info[:2])')-venv")
fi
command -v gcc >/dev/null || manque+=(gcc)
[ ${#manque[@]} -eq 0 ] || echec "Manque (Python 3.12 ou plus, module venv, gcc).\nÀ lancer : sudo apt install ${manque[*]}"

mkdir -p "$app"
touch "$app/$marque"
exec 9>"$app/.verrou"
flock -n 9 || echec "Une installation est déjà en cours dans $app"
mkdir -p "$app/versions" "$app/environnements"

version_neuve=$(mktemp -d "$app/versions/XXXXXX")
chmod 755 "$version_neuve"
mkdir "$version_neuve/code"
trap 'exit 130' INT TERM HUP
trap '[ $? -eq 0 ] || echo "Version en place inchangée. Essai abandonné, à effacer : $version_neuve" >&2' EXIT

contenu=(depoli LICENSE dependances.txt)
if [ -e "$ici/.git" ] && command -v git >/dev/null; then
    git -C "$ici" archive HEAD "${contenu[@]}" | tar -x -C "$version_neuve/code"    # la version commitée
else
    tar -C "$ici" --exclude=__pycache__ --exclude='*.so' -cf - "${contenu[@]}" | tar -x -C "$version_neuve/code"
fi
version=$(sed -n "s/^__version__ = '\(.*\)'$/\1/p" "$version_neuve/code/depoli/__init__.py")
[ -n "$version" ] || echec "Version illisible dans $ici"

unset PYTHONPATH PYTHONHOME
empreinte=$({ "$python" -c 'import os, sys; print(sys.version_info[:2], os.path.realpath(sys.executable))'
              cat "$version_neuve/code/dependances.txt"; } | sha256sum | cut -c 1-16)
env=
for candidat in "$app/environnements/$empreinte".*; do
    if "$candidat/bin/python" -c 'import PySide6.QtWidgets, numpy, tifffile, imagecodecs, PIL, pillow_heif' 2>/dev/null; then
        env=$candidat
    fi
done
if [ -z "$env" ]; then
    echo "Installation des dépendances Python..."
    env=$(mktemp -d "$app/environnements/$empreinte.XXXXXX")
    chmod 755 "$env"
    "$python" -m venv "$env"
    "$env/bin/python" -m pip install -q --disable-pip-version-check -r "$version_neuve/code/dependances.txt" \
        || echec "Dépendances non installées (pip)"
fi
ln -s "../../environnements/${env##*/}" "$version_neuve/env"

# essai de la nouvelle version : noyau compilé, modules, démarrage hors écran
essayer() (
    cd "$version_neuve/code"
    export PYTHONPATH="$version_neuve/code" QT_QPA_PLATFORM=offscreen XDG_CONFIG_HOME="$version_neuve/essai"
    export QT_LOGGING_RULES='default.warning=false'    # bruit du greffon hors écran
    "$version_neuve/env/bin/python" -P -m depoli.compiler >/dev/null || exit 1
    "$version_neuve/env/bin/python" -P -m compileall -q depoli || exit 1
    timeout 120 "$version_neuve/env/bin/python" -P -c '
import depoli.interface.miseajour
from depoli.__main__ import creer
_, fenetre = creer([])
fenetre.arreter()'
)
essayer || echec "Essai de la version $version échoué"
greffon=$(echo "$version_neuve"/env/lib/python*/site-packages/PySide6/Qt/plugins/platforms/libqxcb.so)
if [ -e "$greffon" ]; then
    absentes=$(ldd "$greffon" | awk '/not found/ {print $1}' | sort -u | tr '\n' ' ')
    case $absentes in
        "") ;;
        *libxcb-cursor*) echec "Manque pour Qt : $absentes\nÀ lancer : sudo apt install libxcb-cursor0" ;;
        *) echec "Bibliothèques manquantes pour Qt : $absentes" ;;
    esac
fi
printf '%s\n' "$app" > "$version_neuve/code/INSTALLATION"

# bascule
ln -sfn "versions/${version_neuve##*/}" "$app/courante.neuf"
mv -T "$app/courante.neuf" "$app/courante"
trap - EXIT

mkdir -p "$(dirname "$commande")" "$(dirname "$lanceur")"
cite=$(printf '%s' "$app/courante" | sed "s/'/'\\\\''/g")
cat > "$commande.neuf" <<FIN
#!/bin/sh
# depoli-app=$app
d=\$(readlink -f -- '$cite')
PYTHONPATH="\$d/code" exec "\$d/env/bin/python" -P -m depoli "\$@"
FIN
chmod 755 "$commande.neuf"
mv -f "$commande.neuf" "$commande"

for t in 16 24 32 48 256; do
    mkdir -p "$icones/${t}x$t/apps"
    cp "$version_neuve/code/depoli/icones/depoli-$t.svg" "$icones/${t}x$t/apps/depoli.svg"
done
# Exec : guillemets seulement si le chemin l'exige (xdg-mime ne lit pas la forme entre guillemets)
executer=${commande//%/%%}
reserves=$'[ \t"\'\\\\><~|&;$*?#()`]'
if [[ $commande =~ $reserves ]]; then
    executer=\"$(printf '%s' "$executer" | sed -e 's/[\\"`$]/\\&/g' -e 's/\\/\\\\/g')\"
fi
cat > "$lanceur" <<FIN
[Desktop Entry]
Type=Application
Name=Dépoli
GenericName=Visionneuse d'images
Exec=$executer %f
Icon=depoli
Terminal=false
Categories=Graphics;Viewer;
MimeType=image/tiff;image/jpeg;image/png;image/apng;image/heic;image/heif;image/bmp;image/webp;image/avif;image/jxl;image/gif;image/jp2;image/jpx;image/x-jp2-codestream;image/x-tga;image/vnd.zbrush.pcx;image/x-portable-pixmap;image/x-portable-graymap;image/x-portable-bitmap;image/x-portable-anymap;image/vnd.microsoft.icon;image/x-adobe-dng;image/x-nikon-nef;image/x-canon-cr2;image/x-canon-cr3;image/x-sony-arw;image/x-fuji-raf;image/x-olympus-orf;image/x-panasonic-rw2;image/x-exr;image/fits;application/fits;image/vnd.adobe.photoshop;image/x-xcf;image/svg+xml;image/svg+xml-compressed;
StartupWMClass=depoli
FIN
if command -v desktop-file-validate >/dev/null; then desktop-file-validate "$lanceur" || true; fi
update-desktop-database -q "$donnees/applications" 2>/dev/null || true
# seulement si un cache existe : en créer un masquerait les icônes ajoutées ensuite
[ ! -e "$icones/icon-theme.cache" ] || gtk-update-icon-cache -qtf "$icones" 2>/dev/null || true

echo "Dépoli $version installé dans $app"
case :$PATH: in
    *:"$HOME/.local/bin":*) echo "Lancer : « Dépoli » dans le menu des applications, ou : depoli [fichier]" ;;
    *) echo "Lancer : « Dépoli » dans le menu des applications, ou : $commande [fichier]" ;;
esac

# ce qui ne sert plus est signalé, pas effacé
restes=()
for v in "$app/versions"/*; do
    [ "$v" = "$version_neuve" ] || restes+=("$v")
done
for e in "$app/environnements"/*; do
    [ "$e" = "$env" ] || restes+=("$e")
done
for ancien in "$app/code" "$app/venv"; do
    [ ! -e "$ancien" ] || restes+=("$ancien")
done
if [ ${#restes[@]} -gt 0 ]; then
    echo "Versions précédentes, à effacer après avoir fermé Dépoli :"
    printf '  %s\n' "${restes[@]}"
fi
