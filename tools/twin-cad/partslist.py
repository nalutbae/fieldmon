"""파츠리스트(BOM) 엑셀 → JSON · CSV  (표준 라이브러리만 — openpyxl 불필요)

    python partslist.py "LINK_Part List.xlsx" -o parts.json            # 시트·머리글 행 자동 탐지
    python partslist.py bom.xlsx --sheet "Part list" --header-row 4 -o parts.json

결과
  parts.json  {source, sheet, header_row, columns, items: [{row, no, use, name, spec, maker, qty, note, photo, raw}]}
  parts.csv   같은 내용 (엑셀에서 열어 검토)

- 머리글 행: 위에서 30행 안에서 '품명·규격·수량·제조사…' 같은 머리글 단어가 가장 많은 행
- 병합 셀: 병합 범위 안의 빈 칸은 왼쪽 위 값으로 채우고 merged 에 표시한다 (한 품목이 여러 행에 걸친 BOM — 수량 중복 주의)
- 합계 행은 뺀다
- photo: 그 행에 사진(그림)이 붙어 있으면 true — 판매처 사진은 저작권 때문에 웹에 쓰지 않는다
- 빈 행이 3개 이어지면 표가 끝난 것으로 본다
xlsx 는 zip 이다: workbook.xml(시트 이름) · sharedStrings.xml(문자열) · worksheets/sheetN.xml(셀) · drawings(그림 위치)
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "xdr": "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing",
}
#: 머리글 단어 → 표준 키 (소문자·공백 제거 후 포함 여부로 비교, 위에서부터 먼저 맞는 키)
HEADERS: list[tuple[str, tuple[str, ...]]] = [
    ("no", ("no", "번호", "순번", "item")),
    ("qty", ("수량", "qty", "quantity", "ea")),
    ("maker", ("제조사", "메이커", "maker", "manufacturer", "브랜드", "업체")),
    ("spec", ("규격", "모델", "형번", "model", "partno", "partnumber", "spec", "사양")),
    ("name", ("품명", "부품명", "품목", "name", "description", "명칭")),
    ("use", ("용도", "구분", "위치", "기능", "usage")),
    ("note", ("비고", "note", "remark", "메모")),
]


def col_index(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref).group(0)
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def read_book(path: Path) -> tuple[zipfile.ZipFile, list[tuple[str, str]], list[str]]:
    z = zipfile.ZipFile(path)
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    target = {r.get("Id"): r.get("Target") for r in rels.findall("rel:Relationship", NS)}
    sheets = []
    for s in wb.findall("m:sheets/m:sheet", NS):
        rid = s.get(f"{{{NS['r']}}}id")
        t = target[rid].lstrip("/")
        sheets.append((s.get("name"), t if t.startswith("xl/") else f"xl/{t}"))
    strings: list[str] = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS):
            strings.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
    return z, sheets, strings


def read_sheet(z: zipfile.ZipFile, part: str, strings: list[str]) -> tuple[dict[int, dict[int, str]], set[int], set[tuple[int, int]]]:
    root = ET.fromstring(z.read(part))
    grid: dict[int, dict[int, str]] = {}
    for c in root.iter(f"{{{NS['m']}}}c"):
        ref = c.get("r")
        r = int(re.search(r"\d+", ref).group(0))
        t = c.get("t")
        v = c.find("m:v", NS)
        if t == "s" and v is not None:
            val = strings[int(v.text)]
        elif t == "inlineStr":
            val = "".join(x.text or "" for x in c.iter(f"{{{NS['m']}}}t"))
        else:
            val = v.text if v is not None and v.text is not None else ""
            if re.fullmatch(r"-?\d+\.0+", val):
                val = val.split(".")[0]
        if val.strip():
            grid.setdefault(r, {})[col_index(ref)] = val.strip()
    # 병합 셀 채우기 (채운 칸은 filled 에 기록 — 수량을 두 번 세지 않게)
    filled: set[tuple[int, int]] = set()
    for mc in root.iter(f"{{{NS['m']}}}mergeCell"):
        a, b = mc.get("ref").split(":")
        r0, r1 = int(re.search(r"\d+", a).group(0)), int(re.search(r"\d+", b).group(0))
        c0, c1 = col_index(a), col_index(b)
        top = grid.get(r0, {}).get(c0)
        if top is None:
            continue
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                if c not in grid.setdefault(r, {}):
                    grid[r][c] = top
                    filled.add((r, c))
    # 그림이 붙은 행 (0-based → 1-based)
    photo_rows: set[int] = set()
    rel_path = part.replace("worksheets/", "worksheets/_rels/") + ".rels"
    if rel_path in z.namelist():
        for rel in ET.fromstring(z.read(rel_path)).findall("rel:Relationship", NS):
            if rel.get("Type", "").endswith("/drawing"):
                dpath = "xl/" + rel.get("Target").replace("../", "")
                if dpath in z.namelist():
                    for frm in ET.fromstring(z.read(dpath)).iter(f"{{{NS['xdr']}}}from"):
                        row = frm.find("xdr:row", NS)
                        if row is not None:
                            photo_rows.add(int(row.text) + 1)
    return grid, photo_rows, filled


def norm(s: str) -> str:
    return re.sub(r"[\s._/()\-]", "", s.lower())


def header_map(row: dict[int, str]) -> dict[int, str]:
    out: dict[int, str] = {}
    used: set[str] = set()
    for c, text in sorted(row.items()):
        n = norm(text)
        for key, words in HEADERS:
            if key in used:
                continue
            if any(w in n for w in words) and len(n) <= 20:
                out[c] = key
                used.add(key)
                break
    return out


def main() -> int:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    ap = argparse.ArgumentParser(description="파츠리스트 엑셀 → JSON·CSV")
    ap.add_argument("xlsx")
    ap.add_argument("-o", "--out", default="parts.json")
    ap.add_argument("--sheet", help="시트 이름 (기본: 머리글이 가장 잘 맞는 시트)")
    ap.add_argument("--header-row", type=int, help="머리글 행 번호 (기본: 자동)")
    args = ap.parse_args()

    z, sheets, strings = read_book(Path(args.xlsx))
    best = None
    for name, part in sheets:
        if args.sheet and name != args.sheet:
            continue
        grid, photos, filled = read_sheet(z, part, strings)
        rows = [args.header_row] if args.header_row else sorted(grid)[:30]
        for r in rows:
            hm = header_map(grid.get(r, {}))
            score = len(hm) + (2 if "name" in hm or "spec" in hm else 0)
            if best is None or score > best[0]:
                best = (score, name, r, hm, grid, photos, filled)
    if not best or best[0] < 3:
        print("머리글 행을 찾지 못했습니다 — --sheet / --header-row 로 지정하세요", file=sys.stderr)
        return 1
    _, sheet, hr, hm, grid, photos, filled = best
    raw_headers = {c: grid[hr][c] for c in grid[hr]}
    items = []
    empty = 0
    for r in range(hr + 1, max(grid) + 1):
        row = grid.get(r, {})
        if not any(row.get(c) for c in hm):
            empty += 1
            if empty >= 3:
                break
            continue
        empty = 0
        item = {"row": r}
        for c, key in hm.items():
            item[key] = row.get(c, "")
        if norm(item.get("no", "")) in ("합계", "total", "계", "sum", "소계"):
            continue
        item["photo"] = r in photos
        merged = [key for c, key in hm.items() if (r, c) in filled]
        if merged:
            item["merged"] = merged  # 위 행과 병합된 칸 (예: 여러 행이 한 품목 — 수량 중복 주의)
        item["raw"] = {raw_headers.get(c, f"col{c}"): v for c, v in sorted(row.items())}
        items.append(item)

    out = Path(args.out)
    data = {"source": Path(args.xlsx).name, "sheet": sheet, "header_row": hr,
            "columns": {raw_headers[c]: k for c, k in hm.items()}, "items": items}
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    keys = ["row", "no", "use", "name", "spec", "maker", "qty", "note", "photo", "merged"]
    with out.with_suffix(".csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(keys)
        for it in items:
            w.writerow([" ".join(it.get(k, [])) if k == "merged" else it.get(k, "") for k in keys])
    print(f"{data['source']} · 시트 '{sheet}' · 머리글 {hr}행 {data['columns']}")
    print(f"품목 {len(items)}개 (사진 붙은 행 {sum(1 for i in items if i['photo'])}) → {out} · {out.with_suffix('.csv')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
