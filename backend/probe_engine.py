"""임시 진단 스크립트 — engine의 타입 지원 범위와 시뮬레이터 크래시 재현."""
import traceback

from app import engine

print("=== decode/encode 지원 타입 확인 ===")
for t in ["INT16", "UINT16", "UINT8", "UINT32", "INT32", "FLOAT32", "BIT"]:
    try:
        engine.decode_value(b"\x01", t)
        d = "ok"
    except Exception as e:
        d = f"FAIL {type(e).__name__}: {e}"
    try:
        engine.encode_value(1.0, t, 1.0)
        e = "ok"
    except Exception as ex:
        e = f"FAIL {type(ex).__name__}: {ex}"
    print(f"  {t:9s} decode={d:40s} encode={e}")

print()
print("=== slave 2 라운드트립 (팬 RPM UINT16 idx0 len2 / 진동 UINT8 idx2 len1) ===")
payload = bytearray(3)
payload[0:2] = engine.encode_value(880.0, "UINT16", 1.0)
try:
    payload[2:3] = engine.encode_value(2.4, "UINT8", 0.1)
    print("  encode UINT8 ok")
except Exception:
    traceback.print_exc()

print()
print("=== 빌드된 프레임 파싱 (slave 1 정상 케이스) ===")
f = engine.build_frame(1, engine.encode_value(120, "UINT16", 0.1) + engine.encode_value(899, "INT16", 0.1))
print("  frame:", f.hex(" ").upper())
print("  parsed:", engine.parse_frame(f))
