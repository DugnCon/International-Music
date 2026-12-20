#!/bin/bash
cd "$(dirname "$0")/.." || exit 1
PIDF=app/.pid
stop() { [ -f $PIDF ] && kill "$(cat $PIDF)" 2>/dev/null; rm -f $PIDF; }
start() {
  PORT=${PORT:-8765} nohup nice -n 19 python3 app/server.py > logs/app_server.log 2>&1 &
  echo $! > $PIDF
  for i in $(seq 1 30); do curl -s "http://127.0.0.1:${PORT:-8765}/api/status" && echo && return 0; sleep 1; done
  echo "không khởi động được, xem logs/app_server.log"; tail -5 logs/app_server.log
}
case "$1" in start) start ;; stop) stop ;; restart) stop; sleep 1; start ;; *) echo "dùng: $0 start|stop|restart" ;; esac
