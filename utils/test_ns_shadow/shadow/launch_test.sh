#!/usr/bin/env bash
#
echo launching test...
shadow --progress true --parallelism 4 shadow.yaml > shadow.log 2>&1
