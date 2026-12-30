#!/usr/bin/env bash

# Used by lannet | p2pnet --app:  start_idss.sh <name> <local-ip> <public-ip> <bootstrap-ip>
# name = h1, h2, ... (h1 is the bootstrap node)

NAME=$1; LOCAL_IP=$2; PUBLIC_IP=$3; BOOT_IP=$4

if [ -z "$IDSS_TEST_DIR" ]; then
    echo "IDSS_TEST_DIR env var not set"
    exit 1
fi

if [ -z "$IDSS_DIR" ]; then
    echo "IDSS_DIR env var not set"
    exit 1
fi

echo "IDSS DIR = $IDSS_DIR"
echo "IDSS_TEST_DIR = $IDSS_TEST_DIR"


IDSS_PORT=${IDSS_PORT:-19000}
P2P_PORT=${P2P_PORT:-19001}
IDSS_NR=${IDSS_NR:-10}
PEER_DIR="$IDSS_TEST_DIR/nodes/$NAME"

echo "NAME = $NAME"
echo "PEER_DIR = $PEER_DIR"

export LD_LIBRARY_PATH="$IDSS_DIR/lib"
echo $LD_LIBRARY_PATH

cat > $PEER_DIR/idss_conf.xml << EOF
<iDSSConf>
  <Settings>
    <Hostname>$NAME.local</Hostname>
    <SystemInfo_SD>$PEER_DIR/info.d/systeminfo_sd</SystemInfo_SD>
    <UserInfo_SD>$PEER_DIR/info.d/server</UserInfo_SD>
    <iNodeInfo_SD>$PEER_DIR/info.d/inodeinfo_sd</iNodeInfo_SD>
    <QueryTempFiles_SD>$PEER_DIR/info.d/query_tempfiles</QueryTempFiles_SD>
    <QueryResults_SD>$PEER_DIR/info.d/query_results</QueryResults_SD>
    <RegistrationPeriod>60</RegistrationPeriod>
    <PurgePeriod>600</PurgePeriod>
    <Sqlite_Db_Path>$PEER_DIR/idss_db</Sqlite_Db_Path>
  </Settings>
</iDSSConf>
EOF

#P2P_PORT=`expr $IDSS_PORT + 1`

ARGS=(-p "$IDSS_PORT"
      -a "$PUBLIC_IP"
      -f $PEER_DIR/idss_conf.xml
      -d 2
      -e $PEER_DIR/idss_stderr
      -l $PEER_DIR/idss_log
      -o "$P2P_PORT"
      -r 0.75)

# Solo i peer hanno IDSS_BOOTSTRAP_IP definita
if [ "$NAME" != h1 ]; then
  ARGS+=(-j "$BOOT_IP:$P2P_PORT")
fi
#export LD_PRELOAD="$IDSS_DIR/utils/nodontroute.so"
cd "$IDSS_DIR"/bin || exit 1
exec "$IDSS_DIR"/bin/idss "${ARGS[@]}"
