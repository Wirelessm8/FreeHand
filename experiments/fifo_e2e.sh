#!/usr/bin/env bash
# E2E тест глобального FIFO: два чата, capacity=1.
# Ожидаем: запрос к модели B приходит только ПОСЛЕ завершения A (не параллельно).
set -u
FH=~/projects/freehand_adv
export FREEHAND_HOME=/tmp/fh_test FREEHAND_API_KEY=dummy
mkdir -p /tmp/fh_test /tmp/fh_proj
kill_port() { local p; p=$(ss -tlnp 2>/dev/null | grep ":$1 " | grep -oE 'pid=[0-9]+' | head -1 | cut -d= -f2); [ -n "$p" ] && kill "$p" 2>/dev/null; }

# 1) фейк-модель с задержкой 3 с
kill_port 5646; sleep 0.5; : > /tmp/fake_llm.log
( cd "$FH/experiments" && FAKE_LLM_DELAY=3 setsid nohup python3 fake_llm_server.py >/dev/null 2>&1 </dev/null & )
sleep 1

# 2) freehand с глобальной очередью
kill_port 5647
( cd "$FH" && uv run freehand --global_queue --parallel-chats 1 --provider openai-chat \
    --api-base http://127.0.0.1:5646/v1 --model fake-llm web --no-open --port 5647 \
    > /tmp/fh_test/web_e2e.log 2>&1 ) &
sleep 3
TOKEN=$(grep -oE 'token=[A-Za-z0-9_-]+' /tmp/fh_test/web_e2e.log | head -1 | cut -d= -f2)
if [ -z "$TOKEN" ]; then echo "НЕТ ТОКЕНА:"; tail -5 /tmp/fh_test/web_e2e.log; kill_port 5646; exit 1; fi
AUTH=(-H 'Content-Type: application/json' -H "Authorization: Bearer $TOKEN"); B=http://127.0.0.1:5647

# 3) доверить папку, создать две сессии
curl -s -X POST "$B/api/trust" "${AUTH[@]}" -d '{"cwd":"/tmp/fh_proj","trusted":true}' >/dev/null
SA=$(curl -s -X POST "$B/api/sessions" "${AUTH[@]}" -d '{"cwd":"/tmp/fh_proj"}' | python3 -c 'import sys,json;print(json.load(sys.stdin).get("id",""))')
SB=$(curl -s -X POST "$B/api/sessions" "${AUTH[@]}" -d '{"cwd":"/tmp/fh_proj"}' | python3 -c 'import sys,json;print(json.load(sys.stdin).get("id",""))')
echo "сессии: A=$SA  B=$SB"

# 4) отправить в A, затем сразу в B
curl -s -X POST "$B/api/sessions/$SA/message" "${AUTH[@]}" -d '{"text":"A","mode":"steer"}' >/dev/null
sleep 0.3
curl -s -X POST "$B/api/sessions/$SB/message" "${AUTH[@]}" -d '{"text":"B","mode":"steer"}' >/dev/null
echo "оба сообщения отправлены; ждём (модель 3с/ход)"
sleep 10

echo "=== запросы к модели (лог фейка) ==="
grep "chat/completions" /tmp/fake_llm.log || echo "(нет запросов!)"
kill_port 5647; kill_port 5646
echo "готово"
