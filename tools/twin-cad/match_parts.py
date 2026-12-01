"""CAD 노드 대장 ↔ 파츠리스트 대조표 초안  (사람·AI 에이전트가 검토해서 '장치 대장'을 만든다)

    python match_parts.py plant.nodes.csv parts.json -o cad_bom.csv

결과
  cad_bom.csv          BOM 품목마다: 일치 수준 · CAD 개수 · CAD 노드 이름 · 메모
  cad_bom.unmatched.csv  BOM 어디에도 안 걸린 CAD 부품 (형상만 있는 부품 — 프로파일·브라켓·대체 모델 후보)

일치 수준
  exact    모델명(규격)이 CAD 노드 이름에 그대로 들어 있다            예) ACP-B10-S150 ↔ ACP-B10-S150(10C720)
  similar  모델 계열은 같고 숫자가 다르다 — CAD 작성자가 라이브러리의 비슷한 모델로 대체한 경우가 많다
                                                                  예) BYD30-DDT ↔ BYD50-DDT
  none     CAD 에 없다 — 동작에 필요한 부품이면 절차적 모델로 보충하고 '추정' 으로 표시한다

원칙: 형상은 CAD, 사양(모델명·제조사·수량)은 BOM. 차이는 지우지 말고 대조표와 화면 정보 카드에 남긴다.
이 결과는 초안이다 — 이름이 전혀 다른 대체 부품(예: 센서 BH4M ↔ BOM E3JK)은 사람이 눈으로 확인해 채운다.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from pathlib import Path

SKIP_SPECS = ("미정", "가공", "na", "n/a", "-", "")


def alnum(s: str) -> str:
    return re.sub(r"[^0-9A-Z]", "", s.upper())


def family(spec: str) -> tuple[str, str] | None:
    """모델명 첫 토큰을 (문자 접두, 숫자 포함 전체)로 — 'BYD30-DDT' → ('BYD', 'BYD30')"""
    tok = re.split(r"[\s\-_/(]", spec.strip().upper())[0]
    tok = re.sub(r"[^0-9A-Z]", "", tok)
    m = re.match(r"[A-Z]{2,}", tok)
    if not m or not re.search(r"\d", tok):
        return None
    return m.group(0), tok


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    ap = argparse.ArgumentParser(description="CAD 노드 대장 ↔ 파츠리스트 대조표 초안")
    ap.add_argument("nodes_csv")
    ap.add_argument("parts_json")
    ap.add_argument("-o", "--out", default="cad_bom.csv")
    args = ap.parse_args()

    with open(args.nodes_csv, encoding="utf-8-sig") as f:
        nodes = list(csv.DictReader(f))
    parts = json.loads(Path(args.parts_json).read_text(encoding="utf-8"))["items"]
    for n in nodes:
        n["key"] = alnum(n["name"])
        n["tris"] = int(n["tris"] or 0)

    def top_hits(pred) -> list[dict]:
        """조건에 맞는 노드 중 조상이 이미 맞은 것은 뺀다 (어셈블리와 그 하위 부품을 두 번 세지 않게)"""
        hits = [n for n in nodes if pred(n)]
        paths = sorted((h["path"] for h in hits), key=len)
        keep = []
        for h in hits:
            if not any(h["path"] != p and h["path"].startswith(p + "/") for p in paths):
                keep.append(h)
        return keep

    used_paths: set[str] = set()
    rows = []
    for it in parts:
        spec = (it.get("spec") or "").strip()
        qty = it.get("qty", "")
        level, hits, memo = "none", [], ""
        if alnum(spec) and spec.lower() not in SKIP_SPECS and len(alnum(spec)) >= 4:
            full = alnum(spec)
            hits = top_hits(lambda n: n["key"].startswith(full) or (len(full) >= 6 and full in n["key"]))
            if hits:
                level = "exact"
            else:
                fam = family(spec)
                if fam:
                    letters, tok = fam
                    hits = top_hits(lambda n: n["key"].startswith(letters) and re.match(rf"{letters}\d", n["key"]) is not None
                                    and not n["key"].startswith(tok))
                    if hits:
                        level = "similar"
                        models = sorted({re.match(rf"{letters}\d+", h["key"]).group(0) for h in hits})
                        memo = f"CAD 는 {', '.join(models)} — BOM {tok} (대체 형상 가능성)"
            if not hits:
                # 토큰 단위 — 'D-C72K' 의 'C72' 처럼 모델명 가운데 토큰이 CAD 이름 앞머리인 경우
                for t in re.split(r"[^0-9A-Z]+", spec.upper()):
                    for cand in (t, re.sub(r"[A-Z]+$", "", t)):
                        if len(cand) >= 3 and re.search(r"[A-Z]", cand) and re.search(r"\d", cand):
                            hits = top_hits(lambda n, c=cand: n["key"].startswith(c))
                            if hits:
                                level, memo = "similar", f"토큰 '{cand}' 일치 — 확인 필요"
                                break
                    if hits:
                        break
        for h in hits:
            used_paths.add(h["path"])
        try:
            q = int(str(qty))
            if hits and len(hits) != q:
                memo = (memo + " · " if memo else "") + f"수량 BOM {q} ≠ CAD {len(hits)}"
        except ValueError:
            pass
        if it.get("merged"):
            memo = (memo + " · " if memo else "") + "위 행과 병합 (같은 품목일 수 있음)"
        rows.append({
            "no": it.get("no", ""), "use": it.get("use", ""), "name": it.get("name", ""), "spec": spec,
            "maker": it.get("maker", ""), "qty": qty, "match": level, "cad_count": len(hits),
            "cad_nodes": " ".join(h["three_name"] for h in hits[:12]) + (" …" if len(hits) > 12 else ""),
            "memo": memo,
        })

    out = Path(args.out)
    with out.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    # BOM 에 안 걸린 CAD 부품 — 형상을 가진 노드 중 조상·자손이 대조된 적 없는 것 (깊이 1~3 의 부품 단위)
    def related(p: str) -> bool:
        return any(p == u or p.startswith(u + "/") or u.startswith(p + "/") for u in used_paths)
    un = [n for n in nodes if n["tris"] > 0 and 1 <= int(n["depth"]) <= 3 and not related(n["path"])]
    un = [n for n in un if not any(n["path"] != m["path"] and n["path"].startswith(m["path"] + "/") for m in un)]
    with out.with_suffix(".unmatched.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "three_name", "tris", "size_x", "size_y", "size_z", "path"])
        for n in un:
            w.writerow([n["name"], n["three_name"], n["tris"], n["size_x"], n["size_y"], n["size_z"], n["path"]])

    cnt = {k: sum(1 for r in rows if r["match"] == k) for k in ("exact", "similar", "none")}
    print(f"BOM {len(rows)}품목: 일치 {cnt['exact']} · 유사 {cnt['similar']} · 없음 {cnt['none']}  →  {out}")
    print(f"BOM 에 안 걸린 CAD 부품 {len(un)}개  →  {out.with_suffix('.unmatched.csv')}")
    for r in rows:
        if r["match"] == "similar" or "≠" in r["memo"]:
            print(f"  No{r['no']:>3} {r['spec'][:24]:24} {r['match']:7} CAD {r['cad_count']:>2}  {r['memo']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
