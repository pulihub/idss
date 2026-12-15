#!/usr/bin/env bash
# Genera un database per ogni nodo di QUESTO host, con i nomi attesi da start_idss.sh:
#   <IDSS_TEST_DIR>/<node_name>/idss_db
# Uso:  generate_dbs.sh <nodi_su_questo_host> <record_per_nodo>

if [[ $# -ne 2 || ! $1 =~ ^[1-9][0-9]*$ || ! $2 =~ ^[1-9][0-9]*$ ]]; then
  echo "Uso: $0 <nodi_su_questo_host> <record_per_nodo>" >&2
  exit 1
fi

N=$1
RECORDS=$2

# Percorsi: tutto sta dentro IDSS_DIR (la cartella idss-bin)
USER_HOME=$(getent passwd "${SUDO_USER:-$(id -un)}" | cut -d: -f6)   # anche con sudo
IDSS_DIR=$(realpath -m -- "${IDSS_DIR:-$USER_HOME/idss_bin}")
IDSS_TEST_DIR=${IDSS_TEST_DIR:-$USER_HOME/idss_tests}          # tutto ciò che riguarda la simulazione
IDSS_NODES_DIR=$IDSS_TEST_DIR/nodes   # una cartella per ogni nodo
TEMPLATE=$IDSS_DIR/server/idss_db
DATAGEN=$IDSS_DIR/utils/datagen.py

echo "I will delete previous test data, if any.\n"
read -p "Press enter to continue. CTRL-C to stop"
sudo rm -rf "$IDSS_TEST_DIR/nodes"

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

  echo "Genero $N database con $RECORDS record ciascuno in $IDSS_NODES_DIR"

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

echo "Fatto: $N database in $IDSS_NODES_DIR"


