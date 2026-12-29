#!/usr/bin/env bash

NODES=${1:-10}
WAIT=${2:-1}

sudo IDSS_DIR="$IDSS_DIR" IDSS_TEST_DIR="$IDSS_TEST_DIR"\
  python3 "$IDSS_DIR"/utils/p2pnet.py --peers $NODES --nat 0 --stagger "$WAIT" \
  --logs "$IDSS_TEST_DIR"/nodes \
  --app "$IDSS_DIR/utils/start_idss.sh {name} {ip} {ip} {boot}"
