#!/usr/bin/env bash
# Однозначная проверка FIFO: опрос state.busy сессий A и B.
set -u
FH=~/projects/freehand_adv
export FREEHAND_HOME=/tmp/fh_test FREEHAND_API_KEY=dummy
mkdir -p /tmp/fh_test /tmp/fh_proj
kill_port() { local p; p=$(ss -tlnp 2>/dev/null | grep ":$1 " | grep -oE 'pid=[0-9]+' | head -1 | cut -d= -f2); [ -n "$p" ] && kill "$p" 2>/dev/null; }

kill_port 5646; sleep 0.5
( cd "$FH/experiments" && FAKE_LLM_DELAY=4 setsid nohup python3 fake_llm_server.py >/dev/null 2>&1 </dev/null & )
kill_port 5647
( cd "$FH" && uv run freehand --global_queue --parallel-chats 1 --provider openai-chat \
    --api-base http://127.0.0.1:5646/v1 --model fake-llm web --no-open --port 5647 \
    > /tmp/fh_test/st.log 2>&1 ) &
sleep 3
TOKEN=$(grep -oE 'token=[A-Za-z0-9_-]+' /tmp/fh_test/st.log | head -1 | cut -d= -f2)
[ -z "$TOKEN" ] && { echo "нет токена"; tail -3 /tmp/fh_test/st.log; kill_port 5646; exit 1; }
getbusy() { curl -s -m2 "http://127.0.0.1:5647/api/sessions/$1" -H "Authorization: Bearer $TOKEN" \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["state"]["busy"])' 2>/dev/null; }
B=http://127.0.0.1:5647
curl -s -X POST "$B/api/trust" -H 'Content-Type: application/json' -H "Authorization: Bearer $TOKEN" -d '{"cwd":"/tmp/fh_proj","trusted":true}' >/dev/null
SA=$(curl -s -X POST "$B/api/sessions" -H 'Content-Type: application/json' -H "Authorization: Bearer $TOKEN" -d '{"cwd":"/tmp/fh_proj"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
SB=$(curl -s -X POST "$B/api/sessions" -H 'Content-Type: application/json' -H "Authorization: Bearer $TOKEN" -d '{"cwd":"/tmp/fh_proj"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
echo "A=${SA:0:18}  B=${SB:0:18};  send A, затем B (модель 4с/ход)"
curl -s -X POST "$B/api/sessions/$SA/message" -H 'Content-Type: application/json' -H "Authorization: Bearer $TOKEN" -d '{"text":"A","mode":"steer"}' >/dev/null
sleep 0.3
curl -s -X POST "$B/api/sessions/$SB/message" -H 'Content-Type: application/json' -H "Authorization: Bearer $TOKEN" -d '{"text":"B","mode":"steer"}' >/dev/null
for i in $(seq 1 30); do
  printf "poll %2d (%4.1fs): A.busy=%-5s B.busy=%-5s\n" "$i" "$(LC_ALL=C awk "BEGIN{print $i*0.5}")" "$(getbusy "$SA")" "$(getbusy "$SB")"
  sleep 0.5
done
kill_port 5647; kill_port 5646
echo "готово"
