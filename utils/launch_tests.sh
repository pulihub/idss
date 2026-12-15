#!/usr/bin/env bash

NODES=${1:-10}
WAIT=${2:-1}

sudo IDSS_DIR=/home/user/idss_bin IDSS_TEST_DIR=/home/user/idss_tests\
  python3 /home/user/idss_bin/utils/p2pnet.py --peers $NODES --nat 0 --stagger "$WAIT" \
  --logs /home/user/idss_test/nodes \
  --app "/home/user/idss_bin/utils/start_idss.sh {name} {ip} {ip} {boot}"
