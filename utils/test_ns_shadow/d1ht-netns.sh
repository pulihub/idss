#!/usr/bin/env bash
# Crea N nodi in network namespace, in topologia instradata (niente bridge),
# con latenza/perdita/banda emulate tra "regioni".
# Uso:  sudo N=100 ./d1ht-netns.sh up | start | down
set -euo pipefail

HOST_ID=${HOST_ID:-1}          # 1..64, diverso su ogni macchina
N=${N:-100}                    # nodi su QUESTA macchina
RANGE=${RANGE:-100.64.0.0/10}  # indirizzi dei nodi: non deve collidere con la LAN
BW=${BW:-100mbit}              # banda in uscita di ogni nodo
LOSS=${LOSS:-0.1%}             # perdita di pacchetti
APP_CMD=${APP_CMD:-}           # es. '/opt/app/node --ip $NODE_IP --bootstrap $BOOTSTRAP'
BATCH=${BATCH:-50}             # nodi avviati per ondata
PAUSE=${PAUSE:-2}              # secondi tra ondate
GW=169.254.1.1

# Percorsi: tutto sta dentro IDSS_DIR (la cartella idss-bin)
USER_HOME=$(getent passwd "${SUDO_USER:-$(id -un)}" | cut -d: -f6)   # anche con sudo
IDSS_DIR=$(realpath -m -- "${IDSS_DIR:-$USER_HOME/idss_builds/idss-bin}")
IDSS_TEST_DIR=$IDSS_DIR/idss-test          # tutto ciò che riguarda la simulazione
IDSS_DB_DIR=$IDSS_TEST_DIR/idss-dbs        # database generati
IDSS_NODES_DIR=$IDSS_TEST_DIR/idss-nodes   # una cartella per ogni nodo
export IDSS_DIR                # passata allo script di avvio dei nodi

# Ogni host usa una /16 dentro RANGE: host 1 -> 100.64.0.0/16, host 2 -> 100.65.0.0/16, ...
IFS=./ read -r NET_A NET_B _ _ NET_LEN <<<"$RANGE"
(( NET_LEN >= 8 && NET_LEN <= 16 )) || { echo "RANGE deve avere prefisso tra /8 e /16" >&2; exit 1; }
MAX_HOSTS=$(( 1 << (16 - NET_LEN) ))
(( HOST_ID >= 1 && HOST_ID <= MAX_HOSTS )) || { echo "HOST_ID deve essere tra 1 e $MAX_HOSTS" >&2; exit 1; }
HOST_B=$(( NET_B + HOST_ID - 1 ))
SUBNET=$NET_A.$HOST_B.0.0/16
BOOTSTRAP=${BOOTSTRAP:-$NET_A.$NET_B.0.1}   # primo nodo dell'host 1

# Latenza one-way in ms [regione sorgente][regione destinazione] (max 8 regioni).
# Valori di esempio: sostituirli con quelli dello scenario da studiare.
REGIONS=4
LAT=( "10 45 75 90"
      "45 10 35 110"
      "75 35 10 70"
      "90 110 70 15" )

node_ip() {                    # $1 = indice nodo
  local r=$(( $1 % REGIONS )) k=$(( $1 / REGIONS ))
  echo "$NET_A.$HOST_B.$(( r * 32 + k / 250 )).$(( k % 250 + 1 ))"
}

fw() {                         # $1 = -I (aggiunge) oppure -D (rimuove)
  local m="-s $RANGE -d $RANGE"
  iptables -t raw "$1" PREROUTING $m -j NOTRACK   # niente conntrack tra nodi
  iptables "$1" FORWARD $m -j ACCEPT
}

tune() {
  sysctl -qw net.ipv4.ip_forward=1
  sysctl -qw net.ipv4.neigh.default.gc_thresh1=16384
  sysctl -qw net.ipv4.neigh.default.gc_thresh2=32768
  sysctl -qw net.ipv4.neigh.default.gc_thresh3=65536
  sysctl -qw net.core.netdev_max_backlog=100000
  sysctl -qw kernel.pid_max=4194304
}

shape() {                      # $1 = namespace, $2 = regione del nodo
  local ns=$1 d ms
  local -a row=( ${LAT[$2]} )
  {
    echo "qdisc add dev eth0 root handle 1: htb default 99"
    echo "class add dev eth0 parent 1: classid 1:1 htb rate $BW quantum 60000"
    echo "class add dev eth0 parent 1:1 classid 1:99 htb rate 1mbit ceil $BW quantum 1514"
    for (( d=0; d<REGIONS; d++ )); do
      ms=${row[$d]}
      echo "class add dev eth0 parent 1:1 classid 1:1$d htb rate 1mbit ceil $BW quantum 1514"
      echo "qdisc add dev eth0 parent 1:1$d handle 1$d: netem delay ${ms}ms $(( ms / 10 ))ms loss $LOSS limit 10000"
      # la regione di destinazione sta nei 3 bit alti del terzo ottetto
      printf 'filter add dev eth0 parent 1: protocol ip prio 1 u32 match u32 0x%08x 0x0000e000 at 16 match ip dst %s flowid 1:1%d\n' \
        $(( d << 13 )) "$RANGE" "$d"
    done
  } | ip netns exec "$ns" tc -batch -
}

check_conflict() {             # la subnet di questo host deve essere libera
  local c
  c=$( { ip -4 route show root $SUBNET
         ip -4 route show match $SUBNET | grep -v '^default'; } || true )
  [[ -z $c ]] && return 0
  printf 'ERRORE: %s è già in uso (conflitto con la LAN, oppure manca un "down"):\n%s\n' \
    "$SUBNET" "$(head -5 <<<"$c")" >&2
  exit 1
}

up() {
  check_conflict
  tune || echo "ATTENZIONE: alcuni sysctl non applicati" >&2
  fw -I || echo "ATTENZIONE: regole firewall non applicate" >&2
  local i ip ns
  for (( i=0; i<N; i++ )); do
    ns=n$i; ip=$(node_ip $i)
    ip netns add $ns
    ip link add v$i type veth peer name eth0 netns $ns
    ip addr add $GW/32 dev v$i
    ip link set v$i up
    ip -n $ns link set lo up
    ip -n $ns addr add $ip/32 dev eth0
    ip -n $ns link set eth0 up
    ip -n $ns route add $GW dev eth0
    ip -n $ns route add default via $GW dev eth0 src $ip
    ip route add $ip/32 dev v$i
    shape $ns $(( i % REGIONS ))
  done
  echo "Creati $N nodi in $SUBNET: $(node_ip 0) ... $(node_ip $(( N - 1 )))"
}

start() {
  [[ -n $APP_CMD ]] || { echo "Impostare APP_CMD" >&2; exit 1; }
  [[ -d $IDSS_DIR ]] || { echo "IDSS_DIR non esiste: $IDSS_DIR" >&2; exit 1; }
  mkdir -p "$IDSS_NODES_DIR"
  # idss-test resta dell'utente proprietario di idss-bin, non di root
  chown --reference="$IDSS_DIR" "$IDSS_TEST_DIR"
  ulimit -n 1048576 2>/dev/null || ulimit -n "$(ulimit -Hn)"
  local i ip dir
  for (( i=0; i<N; i++ )); do
    ip=$(node_ip $i); dir=$IDSS_NODES_DIR/n$i; mkdir -p "$dir"
    ( cd "$dir" && NODE_IP=$ip BOOTSTRAP=$BOOTSTRAP \
        exec ip netns exec n$i sh -c "exec $APP_CMD" >node.log 2>&1 ) &
    # il bootstrap parte per primo e da solo
    if [[ $ip == "$BOOTSTRAP" ]]; then sleep 5
    elif (( i % BATCH == 0 )); then sleep "$PAUSE"; fi
  done
  echo "Avviati $N nodi, cartelle in $IDSS_NODES_DIR"
}

down() {
  local i
  for (( i=0; i<N; i++ )); do
    ip netns pids n$i 2>/dev/null | xargs -r kill 2>/dev/null || true
    ip netns del n$i 2>/dev/null || true
  done
  fw -D 2>/dev/null || true
}

case ${1:-} in
  up) up ;; start) start ;; down) down ;;
  *) echo "Uso: $0 up|start|down" >&2; exit 1 ;;
esac
