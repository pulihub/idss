#!/usr/bin/env bash

IDSS_DIR=${IDSS_DIR:-"/usr/local"}
IDSS_PORT=${IDSS_PORT:-19000}

export LD_LIBRARY_PATH="$IDSS_DIR/lib:$LD_LIBRARY_PATH"

"$IDSS_DIR"/bin/idss_test_client -h $BOOTSTRAP_NODE_IP -p $IDSS_PORT -v -t $1 -q "SELECT * FROM tb_user;";
