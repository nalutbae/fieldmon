#!/usr/bin/env bash
# FieldMon 백엔드 REST 왕복 검증 — curl 기반 스모크 테스트
# 사용법: bash scripts/smoke_test.sh [BASE_URL]
# 주의: 상태 코드 확인과 본문 확인을 '한 번의 curl'로 처리한다 (POST가 두 번 실행되면 안 됨).
set -uo pipefail

BASE="${1:-http://127.0.0.1:8710}"
PASS=0; FAIL=0
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

c_green() { printf '\033[32m%s\033[0m' "$1"; }
c_red()   { printf '\033[31m%s\033[0m' "$1"; }

LAST_BODY=""
RESP_CODE=""

# req <METHOD> <PATH> [JSON body] → $RESP_CODE / $LAST_BODY 설정
# (명령치환 $(...) 안에서 호출하면 변수가 부모 셸로 전파되지 않으므로 반드시 직접 호출한다)
req() {
  local method="$1" path="$2" body="${3:-}"
  local raw
  if [[ -n "$body" ]]; then
    raw="$(curl -sS -m 10 -X "$method" "$BASE$path" -H 'Content-Type: application/json' -d "$body" -w '\n%{http_code}' 2>"$TMP/err")"
  else
    raw="$(curl -sS -m 10 -X "$method" "$BASE$path" -w '\n%{http_code}' 2>"$TMP/err")"
  fi
  LAST_BODY="${raw%$'\n'*}"
  RESP_CODE="${raw##*$'\n'}"
}

# check <이름> <기대상태> <METHOD> <PATH> [JSON body]
check() {
  local name="$1" expect="$2" method="$3" path="$4" body="${5:-}"
  local code; req "$method" "$path" "$body"; code="$RESP_CODE"
  if [[ "$code" == "$expect" ]]; then
    PASS=$((PASS+1)); printf '  [%s] %-40s %-6s %s\n' "$(c_green OK)" "$name" "$method" "$path"
  else
    FAIL=$((FAIL+1)); printf '  [%s] %-40s %-6s %s (기대 %s, 실제 %s)\n' "$(c_red FAIL)" "$name" "$method" "$path" "$expect" "$code"
    printf '         본문: %s\n' "${LAST_BODY:0:240}"
  fi
}

json_id() { printf '%s' "$1" | sed -n 's/.*"id"[: ]*\([0-9][0-9]*\).*/\1/p'; }

echo "=============================================================="
echo " FieldMon REST 스모크 테스트 — $BASE"
echo "=============================================================="

echo "[1] 읽기 엔드포인트"
check "헬스체크"          200 GET "/api/health"
check "통계"              200 GET "/api/stats"
check "기기 목록"         200 GET "/api/devices"
check "포인트 목록"       200 GET "/api/datapoints"
check "포인트 필터"       200 GET "/api/datapoints?device_id=1"
check "관계 목록"         200 GET "/api/relations"
check "텔레메트리 로그"   200 GET "/api/logs?limit=3"
check "시리얼 설정 조회"  200 GET "/api/serial/config"
check "시리얼 포트 목록"  200 GET "/api/serial/ports"

echo "[2] 기기 CRUD"
req POST /api/devices '{"slave_address":201,"name":"검증용 더미 기기","description":"smoke test","pos_x":1,"pos_y":2,"pos_z":3,"mesh_id":"box"}'
DEV_ID="$(json_id "$LAST_BODY")"
if [[ "$RESP_CODE" == "200" || "$RESP_CODE" == "201" ]] && [[ -n "$DEV_ID" ]]; then
  PASS=$((PASS+1)); printf '  [%s] %-40s %-6s %s (id=%s)\n' "$(c_green OK)" "기기 생성" POST "/api/devices" "$DEV_ID"
  check "기기 수정"     200 PUT    "/api/devices/$DEV_ID" '{"name":"검증용 더미 기기(수정)","description":"updated"}'
  check "기기 삭제"     200 DELETE "/api/devices/$DEV_ID"
  check "삭제 후 목록에서 제거" 200 GET "/api/devices"
  if printf '%s' "$LAST_BODY" | grep -q '검증용 더미 기기'; then
    FAIL=$((FAIL+1)); printf '  [%s] %-40s (삭제된 기기가 목록에 남음)\n' "$(c_red FAIL)" "삭제 확인"
  else
    PASS=$((PASS+1)); printf '  [%s] %-40s\n' "$(c_green OK)" "삭제 확인"
  fi
else
  FAIL=$((FAIL+1)); printf '  [%s] %-40s %-6s %s (코드=%s 본문=%s)\n' "$(c_red FAIL)" "기기 생성" POST "/api/devices" "$RESP_CODE" "${LAST_BODY:0:200}"
fi

echo "[3] 데이터포인트 CRUD"
req POST /api/datapoints '{"device_id":1,"name":"검증 포인트","byte_index":8,"byte_length":2,"data_type":"UINT16","scale":0.1,"unit":"bar","alarm_min":0,"alarm_max":100}'
PT_ID="$(json_id "$LAST_BODY")"
if [[ "$RESP_CODE" == "200" || "$RESP_CODE" == "201" ]] && [[ -n "$PT_ID" ]]; then
  PASS=$((PASS+1)); printf '  [%s] %-40s %-6s %s (id=%s)\n' "$(c_green OK)" "포인트 생성" POST "/api/datapoints" "$PT_ID"
  check "포인트 수정"   200 PUT    "/api/datapoints/$PT_ID" '{"name":"검증 포인트(수정)","alarm_max":120}'
  check "포인트 삭제"   200 DELETE "/api/datapoints/$PT_ID"
else
  FAIL=$((FAIL+1)); printf '  [%s] %-40s %-6s %s (코드=%s 본문=%s)\n' "$(c_red FAIL)" "포인트 생성" POST "/api/datapoints" "$RESP_CODE" "${LAST_BODY:0:200}"
fi

echo "[4] 관계 CRUD (1=dev1 토출압력 → 4=dev2 팬RPM, 기기 간 관계)"
req POST /api/relations '{"source_point_id":1,"target_point_id":4,"condition_op":">","threshold":10.0,"description":"검증용 관계","color":"#22d3ee"}'
REL_ID="$(json_id "$LAST_BODY")"
if [[ "$RESP_CODE" == "200" || "$RESP_CODE" == "201" ]] && [[ -n "$REL_ID" ]]; then
  PASS=$((PASS+1)); printf '  [%s] %-40s %-6s %s (id=%s)\n' "$(c_green OK)" "관계 생성" POST "/api/relations" "$REL_ID"
  check "관계 수정"     200 PUT    "/api/relations/$REL_ID" '{"threshold":20.0,"description":"검증용 관계(수정)"}'
  check "관계 삭제"     200 DELETE "/api/relations/$REL_ID"
else
  FAIL=$((FAIL+1)); printf '  [%s] %-40s %-6s %s (코드=%s 본문=%s)\n' "$(c_red FAIL)" "관계 생성" POST "/api/relations" "$RESP_CODE" "${LAST_BODY:0:200}"
fi

echo "[5] 시리얼 설정 / 시뮬레이터 토글"
check "시리얼 설정 수정" 200 PUT  "/api/serial/config" '{"port":"/dev/ttyUSB0","baudrate":115200,"data_bits":8,"parity":"N","stop_bits":1,"frame_timeout_ms":50}'
check "시뮬레이터 ON"    200 POST "/api/serial/simulator" '{"enabled":true}'
check "시뮬레이터 OFF"   200 POST "/api/serial/simulator" '{"enabled":false}'
check "시뮬레이터 재ON"  200 POST "/api/serial/simulator" '{"enabled":true}'

echo "[6] 원시 패킷 주입"
# 유효 프레임: 7E | addr=01 | 03 | len=02 | data=00 64 | CRC16-LE=B9 AF | 7E
check "유효 프레임 주입" 200 POST "/api/serial/inject" '{"hex":"7E 01 03 02 00 64 B9 AF 7E"}'
check "깨진 hex 주입"    400 POST "/api/serial/inject" '{"hex":"ZZZZ"}'
check "CRC 오류 프레임"  400 POST "/api/serial/inject" '{"hex":"7E 01 03 02 00 64 FF FF 7E"}'
check "미등록 slave"      400 POST "/api/serial/inject" '{"hex":"7E 63 03 02 00 64 B9 AF 7E"}'

echo "[7] DB 관리"
check "백업 (GET)"      200 GET  "/api/db/backup"
check "백업 (POST)"     200 POST "/api/db/backup"

echo "[8] 입력 검증 (잘못된 요청 → 4xx, 500이 아니어야 함)"
check "필수값 누락(기기)"     400 POST "/api/devices" '{"name":"주소없는 기기"}'
check "주소 범위 초과"        400 POST "/api/devices" '{"slave_address":999,"name":"범위초과"}'
check "주소 중복"             409 POST "/api/devices" '{"slave_address":1,"name":"중복"}'
check "미존재 기기 FK"        404 POST "/api/datapoints" '{"device_id":99999,"name":"없는기기","byte_index":0,"byte_length":2,"data_type":"UINT16"}'
check "미존재 포인트 FK"      404 POST "/api/relations" '{"source_point_id":99999,"target_point_id":4,"condition_op":">","threshold":1}'
check "미존재 기기 수정"      404 PUT  "/api/devices/99999" '{"name":"없음"}'
check "미존재 기기 삭제"      404 DELETE "/api/devices/99999"
check "알 수 없는 data_type"  400 POST "/api/datapoints" '{"device_id":1,"name":"타입오류","byte_index":20,"byte_length":2,"data_type":"WAT"}'

echo
echo "=============================================================="
if [[ "$FAIL" -eq 0 ]]; then
  printf ' 결과: %s 통과 / %s 실패\n' "$(c_green "$PASS")" "$(c_green 0)"
else
  printf ' 결과: %s 통과 / %s 실패\n' "$(c_green "$PASS")" "$(c_red "$FAIL")"
fi
echo "=============================================================="
exit $(( FAIL > 0 ? 1 : 0 ))
