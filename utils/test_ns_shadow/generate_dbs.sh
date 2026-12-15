#!/usr/bin/env bash
# Genera un database per ogni nodo di QUESTO host, con i nomi attesi da avvia-idss.sh:
#   <IDSS_DIR>/idss-test/idss-dbs/node-<ip-con-trattini>/idss_db
# Uso:  [HOST_ID=n] bash generate_dbs.sh <nodi_su_questo_host> <record_per_nodo>
set -euo pipefail

if [[ $# -ne 2 || ! $1 =~ ^[1-9][0-9]*$ || ! $2 =~ ^[1-9][0-9]*$ ]]; then
  echo "Uso: [HOST_ID=n] $0 <nodi_su_questo_host> <record_per_nodo>" >&2
  exit 1
fi
N=$1                           # come N in d1ht-netns.sh
RECORDS=$2

# Stessi default di d1ht-netns.sh: HOST_ID e RANGE devono coincidere
HOST_ID=${HOST_ID:-1}
RANGE=${RANGE:-100.64.0.0/10}
REGIONS=4                      # deve coincidere con REGIONS in d1ht-netns.sh
IFS=./ read -r NET_A NET_B _ _ NET_LEN <<<"$RANGE"
(( NET_LEN >= 8 && NET_LEN <= 16 )) || { echo "RANGE deve avere prefisso tra /8 e /16" >&2; exit 1; }
MAX_HOSTS=$(( 1 << (16 - NET_LEN) ))
(( HOST_ID >= 1 && HOST_ID <= MAX_HOSTS )) || { echo "HOST_ID deve essere tra 1 e $MAX_HOSTS" >&2; exit 1; }
HOST_B=$(( NET_B + HOST_ID - 1 ))

node_ip() {                    # $1 = indice nodo (stessa formula di d1ht-netns.sh)
  local r=$(( $1 % REGIONS )) k=$(( $1 / REGIONS ))
  echo "$NET_A.$HOST_B.$(( r * 32 + k / 250 )).$(( k % 250 + 1 ))"
}

# Percorsi: tutto sta dentro IDSS_DIR (la cartella idss-bin)
USER_HOME=$(getent passwd "${SUDO_USER:-$(id -un)}" | cut -d: -f6)   # anche con sudo
IDSS_DIR=$(realpath -m -- "${IDSS_DIR:-$USER_HOME/idss_builds/idss-bin}")
IDSS_TEST_DIR=$IDSS_DIR/idss-test          # tutto ciò che riguarda la simulazione
IDSS_DB_DIR=$IDSS_TEST_DIR/idss-dbs        # database generati
IDSS_NODES_DIR=$IDSS_TEST_DIR/idss-nodes   # una cartella per ogni nodo
TEMPLATE=$IDSS_DIR/server/idss_db
DATAGEN=$IDSS_DIR/bin/datagen.py

for f in "$TEMPLATE" "$DATAGEN"; do
  [[ -f $f ]] || { echo "File non trovato: $f" >&2; exit 1; }
done

# Interprete Python: il primo che ha il modulo Faker
if [[ -z ${PYTHON:-} ]]; then
  for p in "$IDSS_DIR/pyenv/bin/python3" /usr/bin/python3; do
    if [[ -x $p ]] && "$p" -c 'import faker' 2>/dev/null; then PYTHON=$p; break; fi
  done
fi
[[ -n ${PYTHON:-} ]] && "$PYTHON" -c 'import faker' ||
  { echo "Nessun Python con il modulo Faker (impostare PYTHON=/percorso/python3)" >&2; exit 1; }

echo "Genero $N database con $RECORDS record ciascuno in $IDSS_DB_DIR (HOST_ID=$HOST_ID, Python: $PYTHON)"

for (( i=0; i<N; i++ )); do
  ip=$(node_ip $i)
  name=node-${ip//./-}
  dir=$IDSS_DB_DIR/$name
  echo "[$(( i + 1 ))/$N] $name"
  mkdir -p "$dir"
  # si riparte sempre dal template: rieseguire lo script non accumula record
  cp "$TEMPLATE" "$dir/idss_db.tmp"
  # senza NODE_NAME nell'ambiente, datagen.py usa l'ora corrente come seme
  env -u NODE_NAME "$PYTHON" "$DATAGEN" "$dir/idss_db.tmp" "$RECORDS"
  # il database compare con il nome definitivo solo se la generazione è riuscita
  mv "$dir/idss_db.tmp" "$dir/idss_db"
done

echo "Fatto: $N database in $IDSS_DB_DIR"
