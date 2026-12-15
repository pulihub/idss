#!/usr/bin/env bash

IDSS_DIR=${IDSS_DIR:-/usr/local}
QUERY_NODE_IP=${QUERY_NODE_IP:-127.0.0.1}

export LD_LIBRARY_PATH="$IDSS_DIR/lib"

cd "$IDSS_DIR"/bin
"$IDSS_DIR"/bin/idss_get_file_client -h $QUERY_NODE_IP -q $1;
ls 10.* | wc -l
exec cat $1.xml | head -n 10
