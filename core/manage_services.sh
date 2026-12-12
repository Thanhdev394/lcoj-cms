#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
RUN=/opt/cms-run/run
PY=/opt/cms-run/bin/python
THEMIS_DIR=/mnt/d/PhongThi/Themis
CONTEST_ID=1
command=${1:-}
[[ -n $command ]] || { echo 'Usage: manage_services.sh start|stop|restart|status [--themis-dir PATH]' >&2; exit 2; }
shift
while (($#)); do
  case "$1" in
    --themis-dir) [[ $# -ge 2 ]] || exit 2; THEMIS_DIR=$2; shift 2 ;;
    --contest-id) [[ $# -ge 2 && $2 =~ ^[0-9]+$ ]] || exit 2; CONTEST_ID=$2; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done
mkdir -p "$RUN"
export CMS_CONFIG=/opt/cms-run/etc/cms.toml CMS_RANKING_CONFIG=/opt/cms-run/etc/cms_ranking.toml
names=(log ranking contest admin bridge proctor)
valid_pid() {
  local name=$1 pid
  [[ -f $RUN/$name.pid ]] || return 1
  read -r pid < "$RUN/$name.pid"
  [[ $pid =~ ^[0-9]+$ && -r /proc/$pid/cmdline ]] || return 1
  case "$name" in
    log) needle=cmsLogService;; ranking) needle=cmsRankingWebServer;;
    contest) needle=cmsContestWebServer;; admin) needle=cmsAdminWebServer;;
    bridge) needle=themis_bridge.py;; proctor) needle=proctor_server.py;;
  esac
  tr '\0' '\n' < "/proc/$pid/cmdline" | grep -Fq -- "$needle"
}
start_one() {
  local name=$1; shift
  if valid_pid "$name"; then echo "$name already running"; return; fi
  rm -f "$RUN/$name.pid"
  "$@" >>"$RUN/$name.log" 2>&1 </dev/null &
  local pid=$!
  echo "$pid" > "$RUN/$name.pid"
  sleep 1
  if ! valid_pid "$name"; then echo "$name failed to start; see $RUN/$name.log" >&2; rm -f "$RUN/$name.pid"; return 1; fi
  echo "$name started ($pid)"
}
stop_one() {
  local name=$1 pid i
  if ! valid_pid "$name"; then rm -f "$RUN/$name.pid"; echo "$name stopped"; return; fi
  read -r pid < "$RUN/$name.pid"
  kill -TERM "$pid"
  for ((i=0;i<30;i++)); do
    if ! valid_pid "$name"; then rm -f "$RUN/$name.pid"; echo "$name stopped"; return; fi
    sleep 1
  done
  echo "$name did not stop; refusing to force kill" >&2; return 1
}
start_all() {
  [[ -x $PY && -f $ROOT/bridge/themis_bridge.py ]] || { echo 'CMS runtime or Themis bridge is missing.' >&2; return 1; }
  service postgresql start
  start_one log /opt/cms-run/bin/cmsLogService
  start_one ranking /opt/cms-run/bin/cmsRankingWebServer
  start_one contest /opt/cms-run/bin/cmsContestWebServer -c "$CONTEST_ID"
  start_one admin /opt/cms-run/bin/cmsAdminWebServer
  start_one bridge "$PY" "$ROOT/bridge/themis_bridge.py" --themis-dir "$THEMIS_DIR"
  start_one proctor "$PY" "$ROOT/proctor-hub/proctor_server.py"
}
stop_all() {
  local i failed=0
  for ((i=${#names[@]}-1;i>=0;i--)); do stop_one "${names[i]}" || failed=1; done
  return "$failed"
}
case "$command" in
 start) start_all;; stop) stop_all;; restart) stop_all; start_all;;
 status) failed=0; for name in "${names[@]}"; do if valid_pid "$name"; then echo "$name running"; else echo "$name stopped"; failed=1; fi; done; exit "$failed";;
 *) echo 'Unknown command' >&2; exit 2;;
esac
