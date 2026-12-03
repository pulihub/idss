#!/usr/bin/env bash

IDSS_DIR=${IDSS_DIR:-/usr/local}
IDSS_PORT=${IDSS_PORT:-19000}
P2P_PORT=${P2P_PORT:-19001}
IDSS_NR=${IDSS_NR:-10}

export LD_LIBRARY_PATH="$IDSS_DIR/lib:$LD_LIBRARY_PATH"

python3 /datagen.py "$IDSS_DIR"/server/idss_db $IDSS_NR;

cp /certs/* "$IDSS_DIR"/server
cp /certs/* "$IDSS_DIR"/bin
cp /certs/* /

cat > idss_conf.xml << EOF
<iDSSConf>
  <Settings>
    <Hostname>$HOSTNAME.local</Hostname>
    <SystemInfo_SD>$IDSS_DIR/info.d/systeminfo_sd</SystemInfo_SD>
    <UserInfo_SD>$IDSS_DIR/info.d/server</UserInfo_SD>
    <iNodeInfo_SD>$IDSS_DIR/info.d/inodeinfo_sd</iNodeInfo_SD>
    <QueryTempFiles_SD>$IDSS_DIR/info.d/query_tempfiles</QueryTempFiles_SD>
    <QueryResults_SD>$IDSS_DIR/info.d/query_results</QueryResults_SD>
    <RegistrationPeriod>60</RegistrationPeriod>
    <PurgePeriod>600</PurgePeriod>
    <Sqlite_Db_Path>$IDSS_DIR/server/idss_db</Sqlite_Db_Path>
  </Settings>
</iDSSConf>
EOF

# sed "s/<Hostname>.*<\/Hostname>/<Hostname>"$HOSTNAME.local"<\/Hostname>/g" "$IDSS_DIR"/etc/idss_conf.xml > idss_conf.xml

cp "$IDSS_DIR"/server/idss_db ./idss_db

P2P_PORT=`expr $IDSS_PORT + 1`

ARGS=(-p "$IDSS_PORT"
      -a `hostname -I`
      -f idss_conf.xml
      -d 2
      -e idss_stderr
      -l idss_log
      -o "$P2P_PORT"
      -r 0.75)

# Solo i peer hanno IDSS_BOOTSTRAP_IP definita
if [ -n "$IDSS_BOOTSTRAP_IP" ]; then
  ARGS+=(-j "$IDSS_BOOTSTRAP_IP:$P2P_PORT")
fi

"$IDSS_DIR"/server/idss "${ARGS[@]}"

hostname;
hostname -I;
tail -f /dev/null;
