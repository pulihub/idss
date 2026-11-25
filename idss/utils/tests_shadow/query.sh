#!/usr/bin/env bash

IDSS_DIR="$HOME/idss_builds/idss-bin"
IDSS_PORT=${IDSS_PORT:-19000}
P2P_PORT=${P2P_PORT:-19001}

export LD_LIBRARY_PATH="$IDSS_DIR/lib:$LD_LIBRARY_PATH"

cp "$IDSS_DIR"/certs/* .

"$IDSS_DIR"/bin/idss_test_client -h $QUERYNODE_IP -p $IDSS_PORT -v -t $1 -q "SELECT * FROM tb_user;" > query_answer;
sleep $1;
UQI=$(awk '/UQI/ {print $2}' ./query_answer)
echo $UQI
exec "$IDSS_DIR"/bin/idss_get_file_client -h $QUERYNODE_IP -p $IDSS_PORT -v -q "$UQI";
