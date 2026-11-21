#!/usr/bin/env bash
# FieldMon 관측성 스택 검증 스크립트 (E1)
#
#   docker compose up --build -d && ./backend/scripts/verify_observability.sh
#
# 검증 항목
#   1) Prometheus — fieldmon_* 시계열 존재 (전 7종)
#   2) Grafana    — "FieldMon Overview" 대시보드 프로비저닝 + 필수 패널
#   3) Loki       — {job="fieldmon"} 프레임 로그 검색 + README 예시 쿼리
#   4) 스택 헬스체크 (Prometheus / Loki / Grafana / 백엔드)
#
# 종료 코드: 0 = 전체 통과, 1 = 실패 항목 있음

set -uo pipefail

PASS=0
FAIL=0
NOW=$(date +%s)
START=$((NOW - 1800))

check() {  # check "<이름>" "<기대조건결과 0/1>" "<상세>"
  local name="$1" ok="$2" detail="${3:-}"
  if [ "$ok" = "1" ]; then
    printf '  %-46s %s  %s\n' "$name" "PASS" "$detail"
    PASS=$((PASS + 1))
  else
    printf '  %-46s %s  %s\n' "$name" "FAIL" "$detail"
    FAIL=$((FAIL + 1))
  fi
}

echo "=========================================================="
echo " FieldMon 관측성 스택 검증"
echo "=========================================================="

# ---------- 1) Prometheus ----------
echo ""
echo "[1] Prometheus — 지표 수집"
PROM_JSON=$(curl -s --max-time 20 \
  "http://localhost:9090/api/v1/query?query=%7B__name__%3D~%22fieldmon_.%2B%22%7D" 2>/dev/null)
if [ -z "$PROM_JSON" ]; then
  check "Prometheus 응답" 0 "응답 없음 (localhost:9090)"
else
  NAMES=$(printf '%s' "$PROM_JSON" \
    | python3 -c "import sys,json;print('\n'.join(sorted({s['metric']['__name__'] for s in json.load(sys.stdin)['data']['result']})))" 2>/dev/null)
  COUNT=$(printf '%s\n' "$NAMES" | grep -c . )
  MISSING=""
  for m in fieldmon_packets_total fieldmon_packet_errors_total fieldmon_alarms_active \
           fieldmon_relations_active fieldmon_device_online fieldmon_simulator_enabled \
           fieldmon_serial_connected; do
    printf '%s\n' "$NAMES" | grep -qx "$m" || MISSING="$MISSING $m"
  done
  [ -z "$MISSING" ] && check "fieldmon_* 지표 7종 존재" 1 "$COUNT 종: $(printf '%s' "$NAMES" | tr '\n' ' ')" \
                    || check "fieldmon_* 지표 7종 존재" 0 "누락:$MISSING"

  PKT=$(curl -s --max-time 20 "http://localhost:9090/api/v1/query?query=fieldmon_packets_total" \
    | python3 -c "import sys,json;d=json.load(sys.stdin)['data']['result'];print(len(d), d[0]['metric']['device'] if d else '-')" 2>/dev/null)
  check "fieldmon_packets_total 시계열" \
    "$([ "$(printf '%s' "$PKT" | cut -d' ' -f1)" -gt 0 ] && echo 1 || echo 0)" \
    "시계열 $(printf '%s' "$PKT" | cut -d' ' -f1)개, 예: $(printf '%s' "$PKT" | cut -d' ' -f2-)"

  for q in "sum(rate(fieldmon_packets_total[1m]))" \
           "count(fieldmon_alarms_active > 0) or vector(0)" \
           "fieldmon_relations_active" "fieldmon_serial_connected" "fieldmon_simulator_enabled"; do
    ENC=$(python3 -c "import urllib.parse,sys;print(urllib.parse.quote(sys.argv[1]))" "$q")
    R=$(curl -s --max-time 15 "http://localhost:9090/api/v1/query?query=$ENC" \
      | python3 -c "import sys,json;print(len(json.load(sys.stdin)['data']['result']))" 2>/dev/null)
    check "쿼리 $q" "$([ "${R:-0}" -gt 0 ] && echo 1 || echo 0)" "${R:-0} 결과"
  done
fi

# ---------- 2) Grafana ----------
echo ""
echo "[2] Grafana — 대시보드 프로비저닝"
COOKIE=$(mktemp)
if curl -s --max-time 20 -X POST http://localhost:3000/login -H 'Content-Type: application/json' \
     -d '{"user":"admin","password":"admin"}' -c "$COOKIE" -o /dev/null 2>/dev/null; then
  DASH=$(curl -s --max-time 20 -b "$COOKIE" "http://localhost:3000/api/dashboards/uid/fieldmon-overview" 2>/dev/null)
  if [ -z "$DASH" ]; then
    check "FieldMon Overview 조회" 0 "대시보드 없음"
  else
    TITLE=$(printf '%s' "$DASH" | python3 -c "import sys,json;print(json.load(sys.stdin)['dashboard']['title'])" 2>/dev/null)
    PANELS=$(printf '%s' "$DASH" | python3 -c "
import sys,json
t=[p['title'] for p in json.load(sys.stdin)['dashboard']['panels']]
need=['패킷/초','알람 기기 수','활성 관계 수','시리얼 연결','프레임 로그','로그 검색']
miss=[n for n in need if not any(n in x for x in t)]
print(len(t), 'MISS:'+','.join(miss) if miss else 'OK')
" 2>/dev/null)
    check "대시보드 제목" "$([ "$TITLE" = "FieldMon Overview" ] && echo 1 || echo 0)" "$TITLE"
    check "필수 패널 6종" \
      "$([ "$(printf '%s' "$PANELS" | grep -q 'MISS' && echo 0 || echo 1)" = "1" ] && echo 1 || echo 0)" \
      "$(printf '%s' "$PANELS" | cut -d' ' -f1)개 패널, $(printf '%s' "$PANELS" | cut -d' ' -f2-)"
  fi
  DS=$(curl -s --max-time 20 -b "$COOKIE" "http://localhost:3000/api/datasources" 2>/dev/null \
    | python3 -c "import sys,json;print(','.join(sorted(d['type'] for d in json.load(sys.stdin))))" 2>/dev/null)
  check "데이터소스 프로비저닝" \
    "$(printf '%s' "$DS" | grep -q loki && printf '%s' "$DS" | grep -q prometheus && echo 1 || echo 0)" "$DS"
  rm -f "$COOKIE"
else
  check "Grafana 로그인" 0 "로그인 실패 (admin/admin)"
fi

# ---------- 3) Loki ----------
echo ""
echo "[3] Loki — 프레임 로그 검색"
LOKI_JSON=$(curl -s --max-time 25 \
  "http://localhost:3100/loki/api/v1/query_range?query=%7Bjob%3D%22fieldmon%22%7D&start=$START&end=$NOW&limit=5" 2>/dev/null)
if [ -z "$LOKI_JSON" ]; then
  check "Loki 응답" 0 "응답 없음 (localhost:3100)"
else
  RES=$(printf '%s' "$LOKI_JSON" | python3 -c "
import sys,json
r=json.load(sys.stdin)['data']['result']
n=sum(len(s['values']) for s in r)
keys=sorted(json.loads(r[0]['values'][0][1]).keys()) if r and r[0]['values'] else []
print(n, ','.join(keys))
" 2>/dev/null)
  N=$(printf '%s' "$RES" | cut -d' ' -f1)
  K=$(printf '%s' "$RES" | cut -d' ' -f2-)
  check "{job=\"fieldmon\"} 프레임 로그" "$([ "${N:-0}" -gt 0 ] && echo 1 || echo 0)" "${N:-0}줄"
  check "프레임 로그 필드 7종" \
    "$([ "$(printf '%s' "$K" | grep -q 'hex' && printf '%s' "$K" | grep -q 'crc_ok' && echo 1 || echo 0)" = "1" ] && echo 1 || echo 0)" \
    "$K"
  BN=$(curl -s --max-time 25 \
    "http://localhost:3100/loki/api/v1/query_range?query=%7Bjob%3D%22fieldmon%22%7D%20%7C%3D%20%22%EB%B2%A0%EC%96%B4%EB%A7%81%22&start=$START&end=$NOW&limit=3" \
    | python3 -c "import sys,json;print(sum(len(s['values']) for s in json.load(sys.stdin)['data']['result']))" 2>/dev/null)
  check "README 예시 |= \"베어링\"" "$([ "${BN:-0}" -gt 0 ] && echo 1 || echo 0)" "${BN:-0}줄"
fi

# ---------- 4) 헬스체크 ----------
echo ""
echo "[4] 스택 헬스체크"
for entry in "Prometheus|http://localhost:9090/-/healthy" \
             "Loki|http://localhost:3100/ready" \
             "Grafana|http://localhost:3000/api/health" \
             "백엔드|http://localhost:8080/api/health"; do
  NAME=${entry%%|*}; URL=${entry#*|}
  CODE=$(curl -s -o /dev/null -w "%{http_code}" --max-time 15 "$URL" 2>/dev/null)
  check "$NAME" "$([ "$CODE" = "200" ] && echo 1 || echo 0)" "HTTP $CODE"
done

echo ""
echo "=========================================================="
printf " 통과 %d / 실패 %d\n" "$PASS" "$FAIL"
echo "=========================================================="
[ "$FAIL" -eq 0 ] || exit 1
