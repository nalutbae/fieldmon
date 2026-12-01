"""FieldMon 사용설명서 빌드.

``docs/content/*.md`` (원고) → ``docs/*.html`` (사용자 설명 사이트) + PDF (배포용).

    pip install -r docs/requirements.txt
    python docs/build.py            # 사이트만
    python docs/build.py --pdf      # 사이트 + PDF (설치된 Edge/Chrome 사용)

사이트는 빌드 결과물을 그대로 커밋한다 — 외부 CDN·서버 없이 파일을 열기만 해도 동작하므로
인터넷이 막힌 현장 PC 에서도 볼 수 있고, GitHub Pages 의 "main 브랜치 /docs 폴더" 배포에도
그대로 쓸 수 있다.

원고 규칙
---------
- 파일명 ``NN-slug.md`` → ``slug.html`` (``index.md`` → ``index.html``). 순서는 NN 순.
- 맨 위 front matter: ``title`` (필수), ``nav`` (사이드바 표기), ``group`` (사이드바 묶음),
  ``description`` (요약).
- 다른 장 링크는 원고 파일명으로 쓴다: ``[바이트 테스터](05-devices.md#바이트-테스터)``.
- ``{{svg: 파일명}}`` → ``assets/diagrams/파일명`` 의 SVG 를 본문에 그대로 넣는다 (테마 색 적용).
- 그림: ``![설명](assets/img/x.png)`` — 이어지는 *기울임* 한 줄은 그림 설명이 된다.
- 알림 상자: ``!!! note "제목"`` / ``tip`` / ``warning`` / ``danger`` (들여쓰기 4칸 본문).
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import markdown
from markdown.extensions.toc import slugify_unicode

DOCS = Path(__file__).resolve().parent
CONTENT = DOCS / "content"
ASSETS = DOCS / "assets"
DIAGRAMS = ASSETS / "diagrams"

SITE_TITLE = "FieldMon 사용설명서"
PRODUCT_VERSION = "1.0"
DOC_VERSION = "1.0"
PDF_NAME = "FieldMon_UserManual_KO_v1.0.pdf"
PDF_PATH = DOCS / "download" / PDF_NAME

MD_EXTENSIONS = ["extra", "admonition", "sane_lists", "toc"]
MD_CONFIG = {"toc": {"slugify": slugify_unicode, "toc_depth": "2-3", "permalink": False}}


@dataclass
class Page:
    src: Path
    slug: str
    title: str
    nav: str
    group: str
    description: str
    body_md: str
    html: str = ""
    toc: list = field(default_factory=list)

    @property
    def href(self) -> str:
        return f"{self.slug}.html"


# ---------------------------------------------------------------- 원고 읽기

def parse_front_matter(text: str) -> tuple[dict, str]:
    meta: dict[str, str] = {}
    if text.startswith("---"):
        end = text.find("\n---", 3)
        for line in text[3:end].strip().splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
        text = text[end + 4:].lstrip("\n")
    return meta, text


def load_pages() -> list[Page]:
    pages = []
    for src in sorted(CONTENT.glob("*.md")):
        meta, body = parse_front_matter(src.read_text(encoding="utf-8"))
        stem = src.stem
        slug = "index" if stem in ("index", "00-index") else re.sub(r"^\d+-", "", stem)
        if "title" not in meta:
            sys.exit(f"{src.name}: front matter 에 title 이 없습니다")
        pages.append(Page(src=src, slug=slug, title=meta["title"], nav=meta.get("nav", meta["title"]),
                          group=meta.get("group", ""), description=meta.get("description", ""),
                          body_md=body))
    # 번호만 다른 같은 이름의 원고(예: 장 번호를 바꾸면서 옛 파일을 남긴 경우)는 같은 페이지를
    # 서로 덮어쓰고 사이드바에 두 번 나온다 — 조용히 넘어가지 않고 멈춘다.
    by_slug: dict[str, list[str]] = {}
    for p in pages:
        by_slug.setdefault(p.slug, []).append(p.src.name)
    dupes = {s: names for s, names in by_slug.items() if len(names) > 1}
    if dupes:
        lines = "\n".join(f"  {s}.html ← {', '.join(names)}" for s, names in dupes.items())
        sys.exit(f"같은 페이지로 만들어지는 원고가 여러 개입니다. 옛 파일을 지우거나 이름을 바꾸세요:\n{lines}")
    return pages


def check_links(pages: list[Page]) -> None:
    """원고 사이 링크 대상이 없으면 경고한다 (장 번호를 바꾼 뒤 남은 옛 링크 찾기)."""
    names = {p.src.name for p in pages}
    broken = []
    for p in pages:
        for target in re.findall(r"\]\(([\w.-]+\.md)(?:#[^)]*)?\)|href=\"([\w.-]+\.md)", p.body_md):
            name = target[0] or target[1]
            if name not in names:
                broken.append(f"  {p.src.name} → {name}")
    if broken:
        print("경고: 없는 원고로 가는 링크\n" + "\n".join(sorted(set(broken))))


# ---------------------------------------------------------------- 변환

def expand_includes(md_text: str) -> str:
    def svg(m: re.Match) -> str:
        raw = (DIAGRAMS / m.group(1).strip()).read_text(encoding="utf-8")
        raw = re.sub(r"<\?xml[^>]*>\s*", "", raw)
        raw = "\n".join(line for line in raw.splitlines() if line.strip())  # 빈 줄 = 원시 HTML 블록 종료
        return f'<figure class="diagram">\n{raw}\n</figure>'
    return re.sub(r"\{\{svg:\s*([^}]+)\}\}", svg, md_text)


def render(page: Page, slug_by_src: dict[str, str]) -> None:
    md = markdown.Markdown(extensions=MD_EXTENSIONS, extension_configs=MD_CONFIG)
    body = md.convert(expand_includes(page.body_md))

    # 원고 파일명 링크 → 페이지 링크
    def fix_link(m: re.Match) -> str:
        target, anchor = m.group(1), m.group(2) or ""
        slug = slug_by_src.get(target)
        return f'href="{slug}.html{anchor}"' if slug else m.group(0)
    body = re.sub(r'href="([\w.-]+\.md)(#[^"]*)?"', fix_link, body)

    # 그림 + 바로 뒤 기울임 문단 → <figure><figcaption>
    body = re.sub(
        r'<p><img ([^>]*?)\s*/?>\s*(?:<br\s*/?>\s*)?<em>(.*?)</em></p>',
        r'<figure><img \1 loading="lazy"><figcaption>\2</figcaption></figure>', body, flags=re.S)
    body = re.sub(r'<p><img ([^>]*?)\s*/?></p>', r'<figure><img \1 loading="lazy"></figure>', body)
    # 표는 가로 스크롤 래퍼로 감싼다 (모바일)
    body = body.replace("<table>", '<div class="table-wrap"><table>').replace("</table>", "</table></div>")
    page.html = body
    page.toc = [t for t in md.toc_tokens]


def plain_text(fragment: str) -> str:
    text = re.sub(r"<(script|style|svg)[\s\S]*?</\1>", " ", fragment)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def search_entries(page: Page) -> list[dict]:
    """h2 단위로 쪼갠 검색 색인."""
    parts = re.split(r'(<h2 id="[^"]+">.*?</h2>)', page.html)
    entries = [{"t": page.title, "u": page.href, "s": "", "x": plain_text(parts[0])[:2000]}]
    for i in range(1, len(parts), 2):
        m = re.match(r'<h2 id="([^"]+)">(.*?)</h2>', parts[i])
        entries.append({"t": page.title, "u": f"{page.href}#{m.group(1)}", "s": plain_text(m.group(2)),
                        "x": plain_text(parts[i + 1] if i + 1 < len(parts) else "")[:2000]})
    return entries


# ---------------------------------------------------------------- 사이트

def nav_html(pages: list[Page], current: Page) -> str:
    out, group = [], None
    for p in pages:
        if p.group != group:
            if group is not None:
                out.append("</ul>")
            group = p.group
            if group:
                out.append(f'<p class="nav-group">{html.escape(group)}</p>')
            out.append("<ul>")
        cls = ' class="active" aria-current="page"' if p is current else ""
        out.append(f'<li><a href="{p.href}"{cls}>{html.escape(p.nav)}</a></li>')
    out.append("</ul>")
    return "\n".join(out)


def toc_html(page: Page) -> str:
    items = []
    for h2 in page.toc:
        items.append(f'<li><a href="#{h2["id"]}">{h2["name"]}</a>')
        if h2.get("children"):
            items.append("<ul>" + "".join(
                f'<li><a href="#{h3["id"]}">{h3["name"]}</a></li>' for h3 in h2["children"]) + "</ul>")
        items.append("</li>")
    if not items:
        return ""
    return f'<nav class="page-toc" aria-label="이 페이지 목차"><p>이 페이지에서</p><ul>{"".join(items)}</ul></nav>'


PAGE_TEMPLATE = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{description}">
<link rel="icon" href="assets/img/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="assets/css/site.css">
<script>try{{var t=localStorage.getItem('fm-doc-theme');if(t)document.documentElement.dataset.theme=t}}catch(e){{}}</script>
</head>
<body>
<a class="skip" href="#main">본문으로 건너뛰기</a>
<header class="topbar">
  <button class="menu-btn" type="button" aria-label="목차 열기" aria-expanded="false" aria-controls="sidebar">☰</button>
  <a class="brand" href="index.html"><img src="assets/img/favicon.svg" alt="" width="24" height="24"><span>FieldMon <b>사용설명서</b></span></a>
  <div class="search">
    <input id="search" type="search" placeholder="설명서 검색 (/)" autocomplete="off" aria-label="설명서 검색">
    <div id="search-results" class="search-results" role="listbox" hidden></div>
  </div>
  <a class="pdf-btn" href="download/{pdf_name}" download>PDF 받기</a>
  <button class="theme-btn" type="button" aria-label="밝게/어둡게 전환" title="밝게/어둡게 전환">◐</button>
</header>
<div class="layout">
  <aside id="sidebar" class="sidebar">
    <nav aria-label="설명서 목차">
{nav}
    </nav>
    <p class="version">FieldMon v{product_version} · 문서 {doc_version}<br>{date}</p>
  </aside>
  <main id="main" class="content">
    <article>
{body}
    </article>
    <nav class="pager" aria-label="이전/다음">{pager}</nav>
  </main>
  {toc}
</div>
<div id="lightbox" class="lightbox" hidden><img alt=""><p></p></div>
<script src="assets/js/search-index.js"></script>
<script src="assets/js/site.js"></script>
</body>
</html>
"""


def pager_html(pages: list[Page], i: int) -> str:
    out = []
    if i > 0:
        p = pages[i - 1]
        out.append(f'<a class="prev" href="{p.href}"><small>이전</small>{html.escape(p.nav)}</a>')
    else:
        out.append("<span></span>")
    if i < len(pages) - 1:
        p = pages[i + 1]
        out.append(f'<a class="next" href="{p.href}"><small>다음</small>{html.escape(p.nav)}</a>')
    return "".join(out)


def build_site(pages: list[Page], today: str) -> None:
    for old in DOCS.glob("*.html"):
        old.unlink()
    index = []
    for i, p in enumerate(pages):
        title = SITE_TITLE if p.slug == "index" else f"{p.title} — {SITE_TITLE}"
        (DOCS / p.href).write_text(PAGE_TEMPLATE.format(
            title=html.escape(title), description=html.escape(p.description), nav=nav_html(pages, p),
            body=p.html, toc=toc_html(p), pager=pager_html(pages, i), pdf_name=PDF_NAME,
            product_version=PRODUCT_VERSION, doc_version=DOC_VERSION, date=today), encoding="utf-8")
        index.extend(search_entries(p))
    (ASSETS / "js" / "search-index.js").write_text(
        "window.FM_SEARCH=" + json.dumps(index, ensure_ascii=False, separators=(",", ":")) + ";\n",
        encoding="utf-8")
    (DOCS / ".nojekyll").write_text("", encoding="utf-8")
    print(f"사이트: {len(pages)}쪽 → {DOCS}")


# ---------------------------------------------------------------- PDF

def print_html(pages: list[Page], today: str) -> str:
    """모든 장을 한 문서로 — 장마다 id 접두어를 붙여 앵커 충돌을 막는다."""
    chapters, toc = [], []
    for p in pages:
        if p.slug == "index":
            continue
        body = p.html
        body = re.sub(r'id="([^"]+)"', lambda m: f'id="{p.slug}--{m.group(1)}"', body)
        body = re.sub(r'href="#([^"]+)"', lambda m: f'href="#{p.slug}--{m.group(1)}"', body)
        body = re.sub(r'href="([\w-]+)\.html#([^"]+)"', lambda m: f'href="#{m.group(1)}--{m.group(2)}"', body)
        body = re.sub(r'href="([\w-]+)\.html"', lambda m: f'href="#{m.group(1)}"', body)
        body = body.replace('src="assets/', f'src="{ASSETS.as_uri()}/')
        chapters.append(f'<section class="chapter" id="{p.slug}">{body}</section>')
        subs = "".join(f'<li><a href="#{p.slug}--{h["id"]}">{h["name"]}</a></li>' for h in p.toc)
        toc.append(f'<li><a href="#{p.slug}">{html.escape(p.title)}</a><ol>{subs}</ol></li>')
    css = (ASSETS / "css" / "site.css").as_uri()
    pcss = (ASSETS / "css" / "print.css").as_uri()
    logo = (ASSETS / "img" / "favicon.svg").as_uri()
    cover_img = (ASSETS / "img" / "monitor.png").as_uri()
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<title>{SITE_TITLE}</title>
<link rel="stylesheet" href="{css}"><link rel="stylesheet" href="{pcss}"></head>
<body class="print">
<section class="cover">
  <img class="cover-logo" src="{logo}" alt="">
  <p class="cover-kicker">산업용 필드버스 통합 모니터링</p>
  <h1>FieldMon<br><span>사용설명서</span></h1>
  <p class="cover-sub">RS-485 · Modbus RTU · Modbus TCP 장비를 한 화면에서 감시하고,<br>태그·알람·3D 트윈으로 운영하는 방법</p>
  <img class="cover-shot" src="{cover_img}" alt="">
  <p class="cover-meta">FieldMon v{PRODUCT_VERSION} · 문서 버전 {DOC_VERSION} · {today}</p>
</section>
<section class="print-toc"><h1>목차</h1><ol>{''.join(toc)}</ol></section>
{''.join(chapters)}
</body></html>"""


def build_pdf(pages: list[Page], today: str, browser: str) -> None:
    from playwright.sync_api import sync_playwright

    PDF_PATH.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "manual.html"
        src.write_text(print_html(pages, today), encoding="utf-8")
        with sync_playwright() as pw:
            b = (pw.chromium.launch() if browser == "chromium"
                 else pw.chromium.launch(channel=browser))
            page = b.new_page()
            page.goto(src.as_uri(), wait_until="networkidle")
            page.emulate_media(media="print")
            footer = ('<div style="width:100%;font-size:8px;color:#64748b;padding:0 14mm;'
                      'display:flex;justify-content:space-between;font-family:Malgun Gothic,sans-serif">'
                      f'<span>{SITE_TITLE} · v{DOC_VERSION}</span>'
                      '<span><span class="pageNumber"></span> / <span class="totalPages"></span></span></div>')
            page.pdf(path=str(PDF_PATH), format="A4", print_background=True,
                     display_header_footer=True, header_template="<div></div>", footer_template=footer,
                     margin={"top": "16mm", "bottom": "16mm", "left": "14mm", "right": "14mm"},
                     outline=True, tagged=True)
            b.close()
    print(f"PDF: {PDF_PATH} ({PDF_PATH.stat().st_size / 1e6:.1f} MB)")


def main() -> None:
    ap = argparse.ArgumentParser(description="FieldMon 사용설명서 빌드")
    ap.add_argument("--pdf", action="store_true", help="PDF 도 만든다")
    ap.add_argument("--browser", default="msedge", help="PDF 렌더링 브라우저: msedge | chrome | chromium")
    args = ap.parse_args()

    today = dt.date.today().isoformat()
    pages = load_pages()
    check_links(pages)
    slug_by_src = {p.src.name: p.slug for p in pages}
    for p in pages:
        render(p, slug_by_src)
    build_site(pages, today)
    if args.pdf:
        build_pdf(pages, today, args.browser)


if __name__ == "__main__":
    main()
