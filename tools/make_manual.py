#!/usr/bin/env python3
"""Convert docs/PROGRAMMING.sr.md (Serbian manual) into a self-contained
retro HTML manual.

Outputs web/PROGRAMMING.HTML (included on the GALAKSIJA2 USB drive with the
same name). No external assets or network needed.
"""
import html
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "docs", "PROGRAMMING.sr.md")
OUT = os.path.join(ROOT, "web", "PROGRAMMING.HTML")


def inline(text):
    text = html.escape(text, quote=False)
    # inline code
    parts = text.split("`")
    for i in range(1, len(parts), 2):
        parts[i] = "<code>" + parts[i] + "</code>"
    text = "".join(parts)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)
    return text


def slug(s):
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s.strip().lower())
    return s.strip("-") or "section"


def convert(md):
    lines = md.splitlines()
    out = []
    toc = []
    i = 0
    heading_id = 0

    def flush_para(buf):
        if buf:
            out.append("<p>" + inline(" ".join(buf)) + "</p>")
            buf.clear()

    para = []
    while i < len(lines):
        line = lines[i]

        # fenced code block
        if line.startswith("```"):
            flush_para(para)
            lang = line[3:].strip()
            i += 1
            code = []
            while i < len(lines) and not lines[i].startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1  # skip closing fence
            cls = ' class="lang-%s"' % html.escape(lang) if lang else ""
            out.append("<pre><code%s>%s</code></pre>" %
                       (cls, html.escape("\n".join(code))))
            continue

        # headings
        m = re.match(r"^(#{1,3})\s+(.*)$", line)
        if m:
            flush_para(para)
            level = len(m.group(1))
            title = m.group(2).strip()
            if level == 1:
                i += 1
                continue  # page header is rendered separately
            hid = slug(title)
            heading_id += 1
            if level == 2:
                toc.append((hid, title))
            out.append('<h%d id="%s">%s</h%d>' %
                       (level, hid, inline(title), level))
            i += 1
            continue

        # horizontal rule
        if line.strip() == "---":
            flush_para(para)
            out.append("<hr>")
            i += 1
            continue

        # table
        if line.strip().startswith("|") and i + 1 < len(lines) and \
                re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[i + 1]):
            flush_para(para)
            def cells(row):
                return [c.strip() for c in row.strip().strip("|").split("|")]
            head = cells(line)
            i += 2
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(cells(lines[i]))
                i += 1
            t = ["<table><thead><tr>"]
            t += ["<th>%s</th>" % inline(c) for c in head]
            t.append("</tr></thead><tbody>")
            for r in rows:
                t.append("<tr>" + "".join("<td>%s</td>" % inline(c) for c in r) + "</tr>")
            t.append("</tbody></table>")
            out.append("".join(t))
            continue

        # unordered / ordered lists
        m_ul = re.match(r"^\s*[-*]\s+(.*)$", line)
        m_ol = re.match(r"^\s*\d+\.\s+(.*)$", line)
        if m_ul or m_ol:
            flush_para(para)
            ordered = bool(m_ol)
            items = []
            while i < len(lines):
                mm = re.match(r"^\s*[-*]\s+(.*)$", lines[i]) if not ordered else \
                     re.match(r"^\s*\d+\.\s+(.*)$", lines[i])
                if not mm:
                    break
                item = mm.group(1)
                i += 1
                # continuation lines (indented, not new list item / blank)
                while i < len(lines) and (lines[i].startswith("  ") or lines[i].startswith("\t")) \
                        and lines[i].strip() and not lines[i].strip().startswith(("-", "*")):
                    item += " " + lines[i].strip()
                    i += 1
                items.append(item)
            tag = "ol" if ordered else "ul"
            out.append("<%s>" % tag + "".join("<li>%s</li>" % inline(x) for x in items) + "</%s>" % tag)
            continue

        if not line.strip():
            flush_para(para)
            i += 1
            continue

        para.append(line.strip())
        i += 1

    flush_para(para)
    return "\n".join(out), toc


CSS = """
:root { --bg:#0d0b09; --panel:#17130f; --line:#3d3124; --text:#e8dcc4;
        --dim:#a89474; --accent:#f2c46d; --code:#0a0d12; }
* { box-sizing: border-box; }
html, body { margin:0; min-height:100%; }
body { background: radial-gradient(ellipse at 50% 10%, #211a12 0%, var(--bg) 60%);
       color: var(--text); font-family: "DejaVu Sans", "Liberation Sans", Arial, sans-serif;
       line-height: 1.6; padding: 24px 16px 60px; }
.wrap { max-width: 940px; margin: 0 auto; }
header { border:1px solid var(--line); border-radius:12px; padding:20px 24px 16px;
         background: linear-gradient(180deg,#1c1711,#120f0c); margin-bottom:20px;
         box-shadow: 0 12px 34px rgba(0,0,0,.5), inset 0 1px 0 rgba(255,235,200,.08); }
h1 { margin: 6px 0 2px; font-size: clamp(24px, 4vw, 38px); letter-spacing:.06em;
     text-transform: uppercase; color: var(--accent); }
.sub { color: var(--dim); font-size: 13px; letter-spacing:.04em; }
nav.toc { background: var(--panel); border:1px solid var(--line); border-radius:10px;
          padding: 12px 18px; margin-bottom: 24px; font-size: 14px; }
nav.toc b { color: var(--accent); display:block; margin-bottom:4px; letter-spacing:.1em;
            text-transform: uppercase; font-size: 11px; }
nav.toc ol { margin: 0; padding-left: 20px; columns: 2; column-gap: 32px; }
nav.toc a { color: var(--text); text-decoration: none; }
nav.toc a:hover { color: var(--accent); text-decoration: underline; }
main { background: linear-gradient(180deg, rgba(255,255,255,.02), transparent 240px);
       border: 1px solid var(--line); border-radius: 12px; padding: 8px 28px 28px; }
h2 { margin: 30px 0 10px; padding-bottom: 6px; border-bottom: 1px solid var(--line);
     color: var(--accent); font-size: 21px; letter-spacing:.04em; }
h3 { margin: 22px 0 8px; color: #ffd98a; font-size: 16px; letter-spacing:.03em; }
p { margin: 10px 0; }
strong { color: #fff2d6; }
a { color: #8fc4ff; }
code { font-family: "DejaVu Sans Mono", "Liberation Mono", ui-monospace, monospace;
       font-size: 0.92em; background: #1e1913; border: 1px solid #3a2f22;
       border-radius: 4px; padding: 1px 5px; color: #ffe1a3; }
pre { background: var(--code); border: 1px solid #2c3648; border-radius: 8px;
      padding: 14px 16px; overflow-x: auto; }
pre code { background: transparent; border: 0; padding: 0; color: #dfe9ff;
           font-size: 13px; line-height: 1.5; }
table { width: 100%; border-collapse: collapse; margin: 14px 0; font-size: 14px; }
th, td { border: 1px solid #3a2f22; padding: 7px 9px; text-align: left; vertical-align: top; }
th { background: #211a13; color: var(--accent); font-weight: 600; }
tr:nth-child(even) td { background: rgba(255,255,255,.02); }
hr { border: 0; border-top: 1px solid var(--line); margin: 28px 0; }
ul, ol { padding-left: 22px; }
li { margin: 4px 0; }
footer { margin-top: 24px; color: var(--dim); font-size: 12px; text-align:center; }
@media (max-width: 640px) {
  main { padding: 4px 16px 20px; }
  nav.toc ol { columns: 1; }
}
"""


def main():
    md = open(SRC, encoding="utf-8").read()
    body, toc = convert(md)
    toc_html = "".join('<li><a href="#%s">%s</a></li>' % (hid, html.escape(title)) for hid, title in toc)
    page = f"""<!doctype html>
<html lang="sr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Cache-Control" content="no-store">
<title>Galaksija 2.0 — Programerski priručnik</title>
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
<header>
  <h1>Galaksija 2.0</h1>
  <div class="sub">Programerski priručnik · RP2040 referentna mašina · 1986. paralelni univerzum</div>
</header>
<nav class="toc"><b>Sadržaj</b><ol>{toc_html}</ol></nav>
<main>
{body}
</main>
<footer>Galaksija 2.0 programerski priručnik — generisano iz docs/PROGRAMMING.sr.md</footer>
</div>
</body>
</html>
"""
    # Keep the self-contained manual compact enough for the 320 KiB USB image:
    # collapse CSS/HTML whitespace outside <pre> content (code is escaped).
    def _min_css(m):
        c = re.sub(r"/\*.*?\*/", "", m.group(1), flags=re.S)
        c = re.sub(r"\s+", " ", c)
        c = re.sub(r"\s*([{}:;,])\s*", r"\1", c)
        return "<style>" + c.replace(";}", "}").strip() + "</style>"
    page = re.sub(r"<style>(.*?)</style>", _min_css, page, flags=re.S)
    page = re.sub(r">\s+<", "><", page)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(page)
    print("wrote", OUT, len(page), "bytes,", len(toc), "sections")


if __name__ == "__main__":
    main()
