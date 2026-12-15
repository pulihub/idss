#!/usr/bin/env bash

IDSS_DIR=${IDSS_DIR:-"/usr/local"}
IDSS_PORT=${IDSS_PORT:-19000}
QUERY_NODE_IP=${QUERY_NODE_IP:-127.0.0.1}
DELAY=${1:-10}
QUERY=${2:-"SELECT * FROM tb_user;"}

echo "Making query: $QUERY Waiting time: $DELAY"

export LD_LIBRARY_PATH="$IDSS_DIR/lib"
cd "$IDSS_DIR"/bin
echo removing files relative to previous query..
rm -f 10.* *.xml
echo starting query...
"$IDSS_DIR"/bin/idss_test_client -h $QUERY_NODE_IP -p $IDSS_PORT -v -t $1 -q "$QUERY" 

sleep $1


