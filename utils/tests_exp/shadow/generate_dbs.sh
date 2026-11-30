#!/usr/bin/env bash
echo "Generating random dbs for $1 peers, each with $2 records, in idssdbs dir"
IDSS_DIR="$HOME"/idss_builds/idss-bin
export PATH="$IDSS_DIR/pyenv/bin:$PATH"
IDSS_NR=$2
mkdir -p idssdbs
END=$1
for ((i=0;i<END;i++)); do
    echo Generating db for peer $i
    mkdir -p "idssdbs/peer$i"
    cp "$IDSS_DIR"/server/idss_db "idssdbs/peer$i"
    /usr/bin/python3 "$IDSS_DIR"/bin/datagen.py "idssdbs/peer$i/idss_db" $IDSS_NR;
done
