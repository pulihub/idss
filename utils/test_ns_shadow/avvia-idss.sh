#!/usr/bin/env bash
# Avvia un nodo IDSS dentro un namespace creato da d1ht-netns.sh.
# Va usato come APP_CMD: riceve dall'ambiente NODE_IP e BOOTSTRAP.
set -euo pipefail
set -x

: "${NODE_IP:?NODE_IP non definita (lanciare tramite d1ht-netns.sh start)}"
: "${BOOTSTRAP:?BOOTSTRAP non definita (lanciare tramite d1ht-netns.sh start)}"

# Nome univoco del nodo, anche tra host diversi: es. node-100-64-32-1
NODE_NAME=node-${NODE_IP//./-}

# Ogni nodo ha un proprio hostname e un proprio /etc/hosts, come in un container:
# lo script si riesegue in namespace UTS e mount privati.
if [[ -z ${IDSS_ISOLATED:-} ]]; then
  IDSS_ISOLATED=1 exec unshare --uts --mount -- bash "$(readlink -f "$0")" "$@"
fi
hostname "$NODE_NAME"
export HOSTNAME=$NODE_NAME

# Percorsi: tutto sta dentro IDSS_DIR (la cartella idss-bin)
USER_HOME=$(getent passwd "${SUDO_USER:-$(id -un)}" | cut -d: -f6)   # anche con sudo
IDSS_DIR=$(realpath -m -- "${IDSS_DIR:-$USER_HOME/idss_builds/idss-bin}")
IDSS_TEST_DIR=$IDSS_DIR/idss-test          # tutto ciò che riguarda la simulazione
IDSS_DB_DIR=$IDSS_TEST_DIR/idss-dbs        # database generati
IDSS_NODES_DIR=$IDSS_TEST_DIR/idss-nodes   # una cartella per ogni nodo
IDSS_PORT=${IDSS_PORT:-19000}
P2P_PORT=$(( IDSS_PORT + 1 ))

[[ -x $IDSS_DIR/server/idss ]] || { echo "Eseguibile non trovato: $IDSS_DIR/server/idss" >&2; exit 1; }
export LD_LIBRARY_PATH="$IDSS_DIR/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"

# Indice del nodo su questo host, dal nome del namespace (n0, n1, ...)
NS=$(ip netns identify $$)
[[ $NS =~ ^n([0-9]+)$ ]] || { echo "Namespace inatteso: '$NS'" >&2; exit 1; }
IDX=${BASH_REMATCH[1]}

# Sottodirectory del nodo: configurazione, database, certificati, log e risposte
NODE_DIR=$IDSS_NODES_DIR/$NS
mkdir -p "$NODE_DIR"
cd "$NODE_DIR"

printf '127.0.0.1 localhost\n%s %s.local %s\n' "$NODE_IP" "$NODE_NAME" "$NODE_NAME" > hosts
mount --bind hosts /etc/hosts

sed "s/<Hostname>.*<\/Hostname>/<Hostname>$NODE_NAME.local<\/Hostname>/g" \
  "$IDSS_DIR"/etc/idss_conf.xml > idss_conf.xml

# Database: quello con il nome del nodo se esiste, altrimenti si riusano a
# rotazione quelli disponibili in IDSS_DB_DIR
DB=$IDSS_DB_DIR/$NODE_NAME/idss_db
if [[ ! -f $DB ]]; then
  shopt -s nullglob
  TEMPLATES=( "$IDSS_DB_DIR"/*/idss_db )
  (( ${#TEMPLATES[@]} > 0 )) || { echo "Nessun database in $IDSS_DB_DIR/*/idss_db" >&2; exit 1; }
  DB=${TEMPLATES[IDX % ${#TEMPLATES[@]}]}
fi
cp "$DB" ./idss_db
echo "$DB" > db_origine.txt

cp "$IDSS_DIR"/certs/* .

ARGS=(-p "$IDSS_PORT"
      -a "$NODE_IP"
      -f idss_conf.xml
      -d 2
      -e idss_stderr
      -l idss_log
      -o "$P2P_PORT"
      -r 0.75)

# Tutti i nodi tranne il bootstrap si uniscono all'overlay
if [[ $NODE_IP != "$BOOTSTRAP" ]]; then
  ARGS+=(-j "$BOOTSTRAP:$P2P_PORT")
fi

exec "$IDSS_DIR"/server/idss "${ARGS[@]}"
