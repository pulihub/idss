#!/usr/bin/env bash

if [[ $# -ne 1 || ! $1 =~ ^[1-9][0-9]*$ ]]; then
  echo "Use: $0 <waiting time after request (s)> [query string]" >&2
  exit 1
fi

IDSS_DIR=${IDSS_DIR:-"/usr/local"}
IDSS_PORT=${IDSS_PORT:-19000}
QUERY_NODE_IP=${QUERY_NODE_IP:-127.0.0.1}
DELAY=${1:-10}
QUERY=${2:-"SELECT * FROM tb_user;"}

export LD_LIBRARY_PATH="$IDSS_DIR/lib"
cd "$IDSS_DIR"/bin
echo Removing temporary files from previous queries
rm -f 10.* *.xml
echo "Making query: $QUERY Waiting time: $DELAY"
"$IDSS_DIR"/bin/idss_test_client -h $QUERY_NODE_IP -p $IDSS_PORT -t $1 -q "$QUERY" 
sleep $1
