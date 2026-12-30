#! /usr/bin/env bash

PREFIX=${1:-"query"}
QUERY=${2:-"SELECT * FROM tb_user;"}
IDSS_DIR=${IDSS_DIR:-"/usr/local"}
IDSS_TEST_DIR=${IDSS_TEST_DIR:-"$HOME/idss-test"}
IDSS_PORT=${IDSS_PORT:-19000}
QNODE_IP=${QNODE_IP:-127.0.0.1}

export LD_LIBRARY_PATH="$IDSS_DIR/lib"
cd "$IDSS_DIR"/bin
rm -f 10.* *.xml
mkdir -p "$IDSS_TEST_DIR/queries"

TIMES=(5 15 30 60 120)
for t in "${TIMES[@]}"; do
	"$IDSS_DIR"/bin/idss_test_client -h $QNODE_IP -p $IDSS_PORT -t $t -q "$QUERY" > query_out.txt
	sleep $t
	uqi=$(grep -oP 'UQI:\s+\K[0-9]+' query_out.txt 2>/dev/null)
	"$IDSS_DIR"/bin/idss_get_file_client -h $QNODE_IP -q $uqi 2>&1 > /dev/null
	cp "$IDSS_DIR/bin/$uqi.xml" "$IDSS_TEST_DIR"/queries/"$PREFIX"_result_after_"$t"secs.xml 
	echo $t "$uqi".xml
done
