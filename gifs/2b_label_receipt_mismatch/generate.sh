#!/usr/bin/env bash
# Thin wrapper: this demo is recorded by gifs/scripts/record_scenario.sh from
# scenarios/us_2b_10.yaml — fixtures, scripted answers, DAG markers and
# the stitch list all live there.  Extra arguments (e.g. a config path passed
# by build_userstories.sh) are ignored: the scenario materialises its own.
exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../scripts/record_scenario.sh" US-2b.10
