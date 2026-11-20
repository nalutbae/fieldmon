#!/usr/bin/env bash
# FieldMon 런타임 검증 — 시뮬레이터 ON/OFF 토글과 DB 초기화 동작
# 사용법: bash scripts/verify_runtime.sh [BASE_URL]
# (재시작 후 DB 유지 검증은 scripts/verify_persistence.sh 참고)
set -uo pipefail

BASE="${1:-http://127.0.0.1:8710}"
PASS=0; FAIL=0

c_green() { printf '\033[32m%s\033[0m' "$1"; }
c_red()   { printf '\033[31m%s\033[0m' "$1"; }

ok() { PASS=$((PASS+1)); printf '  [%s] %s\n' "$(c_green OK)" "$1"; }
ng() { FAIL=$((FAIL+1)); printf '  [%s] %s\n' "$(c_red FAIL)" "$1"; }

packets() { curl -sS -m 10 "$BASE/api/stats" | sed -n 's/.*"total_packets":\([0-9]*\).*/\1/p'; }
simflag() { curl -sS -m 10 "$BASE/api/serial/config" | sed -n 's/.*"simulator":\([0-9]*\).*/\1/p'; }
devcount() { curl -sS -m 10 "$BASE/api/devices" | python3 -c 'import json,sys; print(len(json.load(sys.stdin)["devices"]))'; }
logcount() { curl -sS -m 10 "$BASE/api/logs?limit=5" | python3 -c 'import json,sys; print(len(json.load(sys.stdin)["logs"]))'; }

echo "=============================================================="
echo " FieldMon 런타임 검증 — $BASE"
echo "=============================================================="

# ---------- 1. 시뮬레이터 ON/OFF 이 실제 패킷 흐름을 멈추는가 ----------
echo "[1] 시뮬레이터 토글 → 패킷 흐름 정지/재개"
curl -sS -m 10 -X POST "$BASE/api/serial/simulator" -H 'Content-Type: application/json' -d '{"enabled":true}' >/dev/null
sleep 3
P1="$(packets)"; sleep 3; P2="$(packets)"
if [[ "$P2" -gt "$P1" ]]; then
  ok "ON 상태에서 패킷 증가 ($P1 → $P2, 3초간 +$((P2-P1)))"
else
  ng "ON 상태에서 패킷이 증가하지 않음 ($P1 → $P2)"
fi

curl -sS -m 10 -X POST "$BASE/api/serial/simulator" -H 'Content-Type: application/json' -d '{"enabled":false}' >/dev/null
sleep 2
P3="$(packets)"; sleep 4; P4="$(packets)"
if [[ "$P4" == "$P3" ]]; then
  ok "OFF 상태에서 패킷 정지 (4초간 $P3 → $P4, 변화 없음)"
else
  ng "OFF 상태인데 패킷이 계속 증가 ($P3 → $P4)"
fi

FLAG="$(simflag)"
if [[ "$FLAG" == "0" ]]; then
  ok "OFF 상태가 DB에 기록됨 (serial_configs.simulator=0)"
else
  ng "DB에 OFF 상태가 기록되지 않음 (simulator=$FLAG)"
fi

curl -sS -m 10 -X POST "$BASE/api/serial/simulator" -H 'Content-Type: application/json' -d '{"enabled":true}' >/dev/null
sleep 3
P5="$(packets)"
if [[ "$P5" -gt "$P4" ]]; then
  ok "재ON 후 패킷 재개 ($P4 → $P5)"
else
  ng "재ON 후 패킷이 증가하지 않음 ($P4 → $P5)"
fi

# ---------- 2. 시뮬레이터 OFF 상태의 기기 온라인 판정 ----------
echo "[2] 시뮬레이터 정지 시 기기 오프라인 판정"
curl -sS -m 10 -X POST "$BASE/api/serial/simulator" -H 'Content-Type: application/json' -d '{"enabled":false}' >/dev/null
sleep 9   # ONLINE_TIMEOUT_S(8초) + 여유
OFFLINE="$(curl -sS -m 10 "$BASE/api/stats" | sed -n 's/.*"devices_online":\([0-9]*\).*/\1/p')"
if [[ "$OFFLINE" == "0" ]]; then
  ok "패킷 정지 후 전 기기 오프라인 판정 (devices_online=0)"
else
  ng "패킷 정지 후에도 온라인으로 남아 있음 (devices_online=$OFFLINE)"
fi
curl -sS -m 10 -X POST "$BASE/api/serial/simulator" -H 'Content-Type: application/json' -d '{"enabled":true}' >/dev/null
sleep 3

# ---------- 3. db/reset ----------
echo "[3] DB 초기화 (POST /api/db/reset)"
RESET_DEV="$(devcount)"
curl -sS -m 10 -X POST "$BASE/api/db/reset" >/dev/null
RESET_DEV2="$(devcount)"
RESET_PKT="$(packets)"
RESET_LOGS="$(logcount)"
if [[ "$RESET_DEV2" == "10" ]]; then
  ok "초기화 후 시드 기기 10대 복원 (이전 $RESET_DEV → $RESET_DEV2)"
else
  ng "초기화 후 기기 수가 10이 아님 ($RESET_DEV2)"
fi
if [[ "$RESET_LOGS" == "0" ]]; then
  ok "초기화 후 텔레메트리 로그 비워짐"
else
  ng "초기화 후 로그가 남아 있음 ($RESET_LOGS건)"
fi
if [[ "$RESET_PKT" == "0" ]]; then
  ok "초기화 후 패킷 카운터 0"
else
  ng "초기화 후 패킷 카운터가 0이 아님 ($RESET_PKT)"
fi
sleep 4
if [[ "$(packets)" -gt 0 ]]; then
  ok "초기화 후 시뮬레이터 정상 동작 재개 (패킷 $(packets))"
else
  ng "초기화 후 시뮬레이터가 동작하지 않음"
fi

echo
echo "=============================================================="
if [[ "$FAIL" -eq 0 ]]; then
  printf ' 결과: %s 통과 / %s 실패\n' "$(c_green "$PASS")" "$(c_green 0)"
else
  printf ' 결과: %s 통과 / %s 실패\n' "$(c_green "$PASS")" "$(c_red "$FAIL")"
fi
echo "=============================================================="
exit $(( FAIL > 0 ? 1 : 0 ))
