#!/bin/sh
# Essai local : faux Hermès, loopback, port 18762. Le port 18761 n'est pas touché.
set -eu
cible=${1:?Usage : lancer-essai.sh <chemin de cible.json>}
ici=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PASEO_POC_PORT=18762 exec /usr/bin/node "$ici/http.mjs" --faux --cible "$cible"
