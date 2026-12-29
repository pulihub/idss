#!/usr/bin/env bash
# Genera un database per ogni nodo della rete da simulare, con i nomi attesi da start_idss.sh:
#   <IDSS_TEST_DIR>/<node_name>/idss_db
# poi lancia mininet con il numero di nodi indicati e per ogni nodo esegue start_idss.sh per avviare idss.
# Uso:  start_test.sh <nodi_su_questo_host> <record_per_nodo>

date;

if [[ $# -ne 4 || ! $2 =~ ^[1-9][0-9]*$ || ! $3 =~ ^[1-9][0-9]*$ || ! $4 =~ ^[1-9][0-9]*$ ]]; then
  echo "Use: $0 <python mininet config> <number of peers> <record_per_peer> <waiting time between app launches (s)>" >&2
  exit 1
fi

NETCONF=$1
N=$2
RECORDS=$3
WAIT_TIME=$4

# Percorsi: tutto sta dentro IDSS_DIR (la cartella idss-bin)
USER_HOME=$(getent passwd "${SUDO_USER:-$(id -un)}" | cut -d: -f6)   # anche con sudo
IDSS_DIR=${IDSS_DIR:-$USER_HOME/idss-bin}
IDSS_TEST_DIR=${IDSS_TEST_DIR:-$USER_HOME/idss-tests}          # tutto ciò che riguarda la simulazione
IDSS_NODES_DIR=$IDSS_TEST_DIR/nodes   # una cartella per ogni nodo
TEMPLATE=$IDSS_DIR/server/idss_db
DATAGEN=$IDSS_DIR/utils/datagen.py

echo "I will delete previous test data, if any."
read -p "Press enter to continue. CTRL-C to stop"
sudo rm -rf "$IDSS_TEST_DIR"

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

  echo "Generating $N database with $RECORDS records each in $IDSS_NODES_DIR"

for (( i=1; i<=N; i++ )); do
  name=h${i}
  dir=$IDSS_NODES_DIR/$name
  echo "[$(( i ))/$N] $name"
  mkdir -p "$dir"
  # si riparte sempre dal template: rieseguire lo script non accumula record
  cp "$TEMPLATE" "$dir/idss_db.tmp"
  # senza NODE_NAME nell'ambiente, datagen.py usa l'ora corrente come seme
  env -u NODE_NAME "$PYTHON" "$DATAGEN" "$dir/idss_db.tmp" "$RECORDS"
  # il database compare con il nome definitivo solo se la generazione è riuscita
  mv "$dir/idss_db.tmp" "$dir/idss_db"
  cp -r "$IDSS_DIR/info.d" "$dir"
done

echo "Done: $N database in $IDSS_NODES_DIR"
echo "Launching mininet with $NETCONF mininet configuration and $N nodes. Waiting time between p2p app start: $WAIT_TIME seconds"
echo "At the end, the mininet prompt will be showed, through which you can interact with the IDSS net."
echo "In order to check the real number of IDSS nodes running, lauch in a separate terminal window: idss_count.sh"

sudo IDSS_DIR="$IDSS_DIR" IDSS_TEST_DIR="$IDSS_TEST_DIR" \
  python3 "$IDSS_DIR/utils/$NETCONF" --peers "$N" --stagger "$WAIT_TIME" \
  --logs "$IDSS_TEST_DIR"/nodes \
  --app "$IDSS_DIR/utils/start_idss.sh {name} {ip} {ip} {boot}"
