#!/usr/bin/env bash

IDSS_DIR=${IDSS_DIR:-/usr/local}
QUERY_NODE=${1:-127.0.0.1}

export LD_LIBRARY_PATH="$IDSS_DIR/lib:$LD_LIBRARY_PATH"

"$IDSS_DIR"/bin/idss_get_file_client -h $QUERY_NODE -q $2;
