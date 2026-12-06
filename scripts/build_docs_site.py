#!/usr/bin/env python3
"""build_docs_site.py — deterministic, zero-slop technical documentation builder for Auto-EDA.

Compiles Auto-EDA's canonical Markdown chapters (`docs/00..07`), benchmark replications
(`examples/eyeriss_168pe`, `examples/tiny_systolic_npu`), 11 skills (`skills/*/SKILL.md`),
7 specialist agent specs (`agents/*.md`), CLI/MCP tool reference, and the interactive
14-layer WebGL GDSII mask explorer (`scripts/export_web_viewer.py`) into a fast,
self-contained static site under `site/`.

Design guarantees:
  * Strictly relative URLs across every page, asset, stylesheet, and search index — works
    identically under GitHub Project Pages (`/Auto-EDA/`), custom subpaths, or `localhost`
    without ever writing a `CNAME` or touching a personal user site (`<user>.github.io`).
  * Zero external runtime dependencies or trackers; offline client-side search (`/` or Ctrl+K)
    across all chapters, error codes (`PDN-0179`, `MPL-0020`, `GRT-0118`), skills, and scripts.
"""
import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GITHUB_BLOB = "https://github.com/amir-ghz/Auto-EDA/blob/main"
GITHUB_TREE = "https://github.com/amir-ghz/Auto-EDA/tree/main"
GITHUB_REPO = "https://github.com/amir-ghz/Auto-EDA"

MANUAL_PAGES: List[Tuple[str, str, str, str]] = [
    ("00", "docs/00_PHILOSOPHY.md",       "manual/00-philosophy.html",       "Philosophy & Gates"),
    ("01", "docs/01_TOOLCHAIN.md",        "manual/01-toolchain.html",        "Free Toolchain & Container"),
    ("02", "docs/02_FLOW.md",             "manual/02-flow.html",             "5-Stage Hierarchical Flow"),
    ("03", "docs/03_HARD_RULES.md",       "manual/03-hard-rules.html",       "13 Hard Rules & Fix Map"),
    ("04", "docs/04_PARALLELISM.md",      "manual/04-parallelism.html",      "128-Core Parallelism"),
    ("05", "docs/05_AREA_METHODOLOGY.md", "manual/05-area-methodology.html", "Area & Honesty Doctrine"),
    ("06", "docs/06_FIGURES.md",          "manual/06-figures.html",          "GDSII Die-Figure Pipeline"),
    ("07", "docs/07_WORKED_EXAMPLE.md",   "manual/07-worked-example.html",   "End-to-End Walkthrough"),
    ("08", "docs/08_RELATED_WORK.md",     "manual/08-related-work.html",     "Related Work & References"),
]

SKILL_ORDER = [
    "sram-planner", "rtl-verify", "block-harden", "chip-assemble",
    "congestion-doctor", "timing-doctor", "area-audit", "pnr-sweep",
    "die-figure", "node-port", "postmortem-distill",
]

AGENT_ORDER = [
    "eda-orchestrator", "rtl-designer", "pnr-engineer", "congestion-doctor",
    "area-analyst", "baseline-researcher", "figure-artist",
]


def slugify(text: str) -> str:
    clean = re.sub(r"`([^`]*)`", r"\1", text)
    clean = re.sub(r"[^\w\s\-]", "", clean).strip().lower()
    return re.sub(r"[\s_]+", "-", clean) or "sec"


def strip_frontmatter(md: str) -> Tuple[Dict[str, str], str]:
    meta: Dict[str, str] = {}
    if md.startswith("---\n"):
        end = md.find("\n---\n", 4)
        if end != -1:
            fm = md[4:end]
            for line in fm.splitlines():
                if ":" in line and not line.startswith(" "):
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip().lstrip(">").strip()
            return meta, md[end + 5:].lstrip("\n")
    return meta, md


# Map repo-relative source paths to site-relative HTML targets
ROUTE_MAP: Dict[str, str] = {
    "README.md": "index.html",
    "examples/eyeriss_168pe": "benchmarks/eyeriss-168pe.html",
    "examples/eyeriss_168pe/README.md": "benchmarks/eyeriss-168pe.html",
    "examples/eyeriss_168pe/ITERATION_LOG.md": "benchmarks/eyeriss-168pe.html#autonomous-convergence-log",
    "examples/eyeriss_168pe/SIGNOFF_CERTIFICATE.md": "benchmarks/eyeriss-168pe.html#signoff-certificate",
    "examples/tiny_systolic_npu": "benchmarks/tiny-systolic-npu.html",
    "examples/tiny_systolic_npu/README.md": "benchmarks/tiny-systolic-npu.html",
    "AGENTS.md": "reference/tools-and-mcp.html",
    "action.yml": "reference/tools-and-mcp.html#github-action-die-shot",
}
for _num, _src, _dst, _lbl in MANUAL_PAGES:
    ROUTE_MAP[_src] = _dst
for _sk in SKILL_ORDER:
    ROUTE_MAP[f"skills/{_sk}"] = f"reference/skills.html#skill-{_sk}"
    ROUTE_MAP[f"skills/{_sk}/SKILL.md"] = f"reference/skills.html#skill-{_sk}"
for _ag in AGENT_ORDER:
    ROUTE_MAP[f"agents/{_ag}.md"] = f"reference/agents.html#agent-{_ag}"
    ROUTE_MAP["agents"] = "reference/agents.html"
ROUTE_MAP["skills"] = "reference/skills.html"
ROUTE_MAP["scripts"] = "reference/tools-and-mcp.html"


def resolve_link(href: str, src_rel_dir: str, page_out_rel: str) -> str:
    if href.startswith(("http://", "https://", "mailto:", "#")):
        return href
    anchor = ""
    path_part = href
    if "#" in href:
        path_part, anchor = href.split("#", 1)
        anchor = "#" + anchor
    norm = os.path.normpath(os.path.join(src_rel_dir, path_part)).replace("\\", "/")
    norm = re.sub(r"^(?:\./)+", "", norm)
    if norm == ".":
        norm = ""
    if norm in ROUTE_MAP:
        target = ROUTE_MAP[norm]
        t_path, t_anc = (target.split("#", 1) + [""])[:2]
        rel = os.path.relpath(t_path, os.path.dirname(page_out_rel) or ".").replace("\\", "/")
        final_anc = anchor or (f"#{t_anc}" if t_anc else "")
        return rel + final_anc
    if norm.startswith("docs/assets/"):
        asset_target = "assets/images/" + os.path.basename(norm)
        return os.path.relpath(asset_target, os.path.dirname(page_out_rel) or ".").replace("\\", "/")
    full_fs = os.path.join(REPO_ROOT, norm)
    if os.path.isdir(full_fs):
        return f"{GITHUB_TREE}/{norm}{anchor}"
    if os.path.isfile(full_fs):
        return f"{GITHUB_BLOB}/{norm}{anchor}"
    return href


def convert_math_inline(s: str) -> str:
    s = s.replace(r"$(65/45)^2 = 2.0864\times$", "(65/45)<sup>2</sup> = 2.0864&times;")
    s = s.replace(r"$(65/45)^2$", "(65/45)<sup>2</sup>")
    s = s.replace(r"\times (65/45)^2", "&times; (65/45)<sup>2</sup>")
    s = s.replace(r"$f_{\max} = 515.2\text{ MHz}$", "<i>f</i><sub>max</sub> = 515.2 MHz")
    s = s.replace(r"$f_{\max}$", "<i>f</i><sub>max</sub>")
    return re.sub(r"\$([^$]+)\$", lambda m: f"<code>{html.escape(m.group(1))}</code>", s)


def render_inline(text: str, src_rel_dir: str, page_out_rel: str) -> str:
    # Protect inline code spans first
    code_tokens: List[str] = []

    def save_code(m: re.Match) -> str:
        code_tokens.append(f"<code>{html.escape(m.group(1))}</code>")
        return f"\x00CODE{len(code_tokens) - 1}\x00"

    s = re.sub(r"`([^`]+)`", save_code, text)
    s = convert_math_inline(s)

    # Protect markdown links [label](url)
    link_tokens: List[str] = []

    def save_link(m: re.Match) -> str:
        lbl_raw, url_raw = m.group(1), m.group(2).strip()
        resolved = resolve_link(url_raw, src_rel_dir, page_out_rel)
        lbl_html = render_inline(lbl_raw, src_rel_dir, page_out_rel)
        ext = ' target="_blank" rel="noopener"' if resolved.startswith("http") else ""
        link_tokens.append(f'<a href="{html.escape(resolved)}"{ext}>{lbl_html}</a>')
        return f"\x00LINK{len(link_tokens) - 1}\x00"

    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", save_link, s)

    # Escape remaining HTML except preserved tags from math helper
    placeholders: List[str] = []

    def save_tag(m: re.Match) -> str:
        placeholders.append(m.group(0))
        return f"\x00TAG{len(placeholders) - 1}\x00"

    s = re.sub(r"</?(?:sup|sub|i)>|&times;", save_tag, s)
    s = html.escape(s)
    for i, t in enumerate(placeholders):
        s = s.replace(f"\x00TAG{i}\x00", t)

    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", s)

    for i, tok in enumerate(link_tokens):
        s = s.replace(f"\x00LINK{i}\x00", tok)
    for i, tok in enumerate(code_tokens):
        s = s.replace(f"\x00CODE{i}\x00", tok)
    return s


def render_markdown(
    md_raw: str,
    src_rel_dir: str,
    page_out_rel: str,
    id_prefix: str = "",
) -> Tuple[str, List[Tuple[int, str, str]]]:
    """Compile GitHub-flavored Markdown into semantic HTML + extracted (level, id, title) TOC."""
    _, md = strip_frontmatter(md_raw)
    lines = md.splitlines()
    out: List[str] = []
    toc: List[Tuple[int, str, str]] = []
    used_ids: Dict[str, int] = {}
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        # Raw centered image HTML block in README/example docs
        if stripped.startswith("<p") and i + 1 < n and "<img " in lines[i + 1]:
            block = [line]
            i += 1
            while i < n and "</p>" not in lines[i]:
                block.append(lines[i])
                i += 1
            if i < n:
                block.append(lines[i])
                i += 1
            raw_html = "\n".join(block)
            raw_html = re.sub(
                r'src="([^"]+)"',
                lambda m: f'src="{html.escape(resolve_link(m.group(1), src_rel_dir, page_out_rel))}"',
                raw_html,
            )
            out.append(f'<div class="doc-figure">{raw_html}</div>')
            continue

        if not stripped:
            i += 1
            continue

        # Horizontal rule
        if re.match(r"^-{3,}\s*$", stripped):
            out.append('<hr class="doc-hr">')
            i += 1
            continue

        # Fenced code block
        m_fence = re.match(r"^```(\S*)\s*$", stripped)
        if m_fence:
            lang = m_fence.group(1) or "text"
            code_lines: List[str] = []
            i += 1
            while i < n and not re.match(r"^```\s*$", lines[i].strip()):
                code_lines.append(lines[i])
                i += 1
            i += 1  # consume closing fence
            escaped_code = html.escape("\n".join(code_lines))
            out.append(
                f'<div class="code-wrap">'
                f'<div class="code-hdr"><span class="code-lang">{html.escape(lang)}</span>'
                f'<button class="copy-btn" type="button">Copy</button></div>'
                f'<pre><code class="lang-{html.escape(lang)}">{escaped_code}</code></pre></div>'
            )
            continue

        # Heading
        m_hdr = re.match(r"^(#{1,4})\s+(.+)$", stripped)
        if m_hdr:
            lvl = len(m_hdr.group(1))
            raw_title = m_hdr.group(2).strip()
            base_id = (id_prefix + slugify(raw_title)).strip("-")
            cnt = used_ids.get(base_id, 0)
            used_ids[base_id] = cnt + 1
            hid = base_id if cnt == 0 else f"{base_id}-{cnt}"
            plain_title = re.sub(r"`([^`]*)`", r"\1", raw_title)
            plain_title = re.sub(r"\*\*([^*]*)\*\*", r"\1", plain_title)
            if lvl in (2, 3):
                toc.append((lvl, hid, plain_title))
            title_html = render_inline(raw_title, src_rel_dir, page_out_rel)
            out.append(f'<h{lvl} id="{hid}">{title_html}<a class="hdr-anchor" href="#{hid}" aria-label="Permalink">#</a></h{lvl}>')
            i += 1
            continue

        # Pipe table
        if "|" in stripped and i + 1 < n and re.match(r"^\s*\|?[\s:\-]+\|[\s:\-|]+$", lines[i + 1]):
            hdr_cells = [c.strip() for c in stripped.strip("|").split("|")]
            sep_cells = [c.strip() for c in lines[i + 1].strip().strip("|").split("|")]
            aligns: List[str] = []
            for sc in sep_cells:
                if sc.startswith(":") and sc.endswith(":"):
                    aligns.append(' style="text-align:center"')
                elif sc.endswith(":"):
                    aligns.append(' style="text-align:right"')
                else:
                    aligns.append("")
            i += 2
            rows_html: List[str] = []
            while i < n and "|" in lines[i] and lines[i].strip():
                rcells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                tds = []
                for ci, cell in enumerate(rcells):
                    al = aligns[ci] if ci < len(aligns) else ""
                    tds.append(f"<td{al}>{render_inline(cell, src_rel_dir, page_out_rel)}</td>")
                rows_html.append("<tr>" + "".join(tds) + "</tr>")
                i += 1
            ths = []
            for ci, cell in enumerate(hdr_cells):
                al = aligns[ci] if ci < len(aligns) else ""
                ths.append(f"<th{al}>{render_inline(cell, src_rel_dir, page_out_rel)}</th>")
            out.append(
                '<div class="table-scroll"><table class="doc-table">'
                f'<thead><tr>{"".join(ths)}</tr></thead>'
                f'<tbody>{"".join(rows_html)}</tbody></table></div>'
            )
            continue

        # Blockquote
        if stripped.startswith(">"):
            q_lines: List[str] = []
            while i < n and lines[i].strip().startswith(">"):
                q_lines.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            inner = render_inline(" ".join(x.strip() for x in q_lines if x.strip()), src_rel_dir, page_out_rel)
            out.append(f'<blockquote class="doc-quote">{inner}</blockquote>')
            continue

        # Unordered or ordered list
        m_ul = re.match(r"^(\s*)([-*])\s+(.+)$", line)
        m_ol = re.match(r"^(\s*)(\d+)\.\s+(.+)$", line)
        if m_ul or m_ol:
            is_ol = bool(m_ol)
            tag = "ol" if is_ol else "ul"
            items: List[str] = []
            while i < n:
                cur = lines[i]
                m_item = re.match(r"^(\s*)(?:\d+\.|[-*])\s+(.+)$", cur)
                if m_item and len(m_item.group(1)) <= 1:
                    item_chunks = [m_item.group(2).strip()]
                    i += 1
                    while i < n:
                        nxt = lines[i]
                        if not nxt.strip():
                            if i + 1 < n and lines[i + 1].startswith("   "):
                                i += 1
                                continue
                            break
                        if re.match(r"^(?:\d+\.|[-*])\s+", nxt.lstrip()) and len(nxt) - len(nxt.lstrip()) <= 1:
                            break
                        if nxt.startswith("  ") or nxt.startswith("\t"):
                            sub_s = nxt.strip()
                            if sub_s.startswith("```"):
                                sub_lang = sub_s[3:].strip() or "bash"
                                sub_code: List[str] = []
                                i += 1
                                while i < n and not lines[i].strip().startswith("```"):
                                    sub_code.append(re.sub(r"^   ", "", lines[i]))
                                    i += 1
                                i += 1
                                item_chunks.append(
                                    f'\n<div class="code-wrap compact"><pre><code>{html.escape(chr(10).join(sub_code))}</code></pre></div>'
                                )
                            elif re.match(r"^[-*]\s+", sub_s):
                                sub_items: List[str] = []
                                while i < n and (lines[i].startswith("  ") or not lines[i].strip()):
                                    if not lines[i].strip():
                                        break
                                    sm = re.match(r"^\s*[-*]\s+(.+)$", lines[i])
                                    if sm:
                                        sub_items.append(sm.group(1).strip())
                                        i += 1
                                    elif sub_items and lines[i].startswith("    "):
                                        sub_items[-1] += " " + lines[i].strip()
                                        i += 1
                                    else:
                                        break
                                sub_html = "".join(
                                    f"<li>{render_inline(si, src_rel_dir, page_out_rel)}</li>" for si in sub_items
                                )
                                item_chunks.append(f"<ul>{sub_html}</ul>")
                            else:
                                item_chunks.append(sub_s)
                                i += 1
                        else:
                            break
                    combined_parts: List[str] = []
                    text_buf: List[str] = []
                    for ch in item_chunks:
                        if ch.startswith("\n<div") or ch.startswith("<ul>"):
                            if text_buf:
                                combined_parts.append(render_inline(" ".join(text_buf), src_rel_dir, page_out_rel))
                                text_buf = []
                            combined_parts.append(ch)
                        else:
                            text_buf.append(ch)
                    if text_buf:
                        txt_joined = " ".join(text_buf)
                        txt_joined = re.sub(r"^\*\*\[x\]\*\*\s*", '<span class="chk done">[DONE]</span> ', txt_joined)
                        txt_joined = re.sub(r"^\*\*\[ \]\*\*\s*", '<span class="chk todo">[NEXT]</span> ', txt_joined)
                        if '<span class="chk' in txt_joined:
                            prefix, rest = txt_joined.split("</span> ", 1)
                            combined_parts.append(prefix + "</span> " + render_inline(rest, src_rel_dir, page_out_rel))
                        else:
                            combined_parts.append(render_inline(txt_joined, src_rel_dir, page_out_rel))
                    items.append(f"<li>{''.join(combined_parts)}</li>")
                else:
                    break
            out.append(f"<{tag} class=\"doc-list\">{''.join(items)}</{tag}>")
            continue

        # Standard paragraph
        para: List[str] = []
        while i < n and lines[i].strip() and not re.match(r"^(#{1,4}\s|```|>\s?|---|\s*[-*]\s|\s*\d+\.\s)", lines[i]):
            if "|" in lines[i] and i + 1 < n and re.match(r"^\s*\|?[\s:\-]+\|", lines[i + 1]):
                break
            para.append(lines[i].strip())
            i += 1
        if para:
            out.append(f"<p>{render_inline(' '.join(para), src_rel_dir, page_out_rel)}</p>")
        else:
            out.append(f"<p>{render_inline(stripped, src_rel_dir, page_out_rel)}</p>")
            i += 1

    return "\n".join(out), toc


SITE_CSS = r"""
:root {
  --bg: #0b0e12;
  --bg-elev: #10151c;
  --bg-code: #0d1218;
  --surface: #141b24;
  --border: #232c3a;
  --border-subtle: #1b2330;
  --text: #e6ecf4;
  --text-body: #c6d0de;
  --muted: #8492a6;
  --accent: #e5b842;
  --accent-dim: rgba(229, 184, 66, 0.12);
  --cyan: #5ec4d4;
  --green: #4cc38a;
  --green-dim: rgba(76, 195, 138, 0.12);
  --mono: "IBM Plex Mono", "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  --sans: "IBM Plex Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
}
html[data-theme="paper"] {
  --bg: #f7f6f2;
  --bg-elev: #efede6;
  --bg-code: #eae7de;
  --surface: #ffffff;
  --border: #d5d2c8;
  --border-subtle: #e3e0d6;
  --text: #14181f;
  --text-body: #2a313d;
  --muted: #5f6978;
  --accent: #9a6b08;
  --accent-dim: rgba(154, 107, 8, 0.10);
  --cyan: #0e6f82;
  --green: #16794b;
  --green-dim: rgba(22, 121, 75, 0.10);
}
* { box-sizing: border-box; margin: 0; padding: 0; }
html { scroll-behavior: smooth; background: var(--bg); color: var(--text); font-family: var(--sans); font-size: 15px; line-height: 1.65; -webkit-font-smoothing: antialiased; }
body { min-height: 100vh; display: flex; flex-direction: column; }
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }

/* Top Header */
.site-hdr {
  position: sticky; top: 0; z-index: 40; height: 54px;
  background: var(--bg-elev); border-bottom: 1px solid var(--border);
  display: flex; align-items: center; justify-content: space-between; padding: 0 20px; gap: 16px;
}
.hdr-left { display: flex; align-items: center; gap: 18px; }
.logo { display: inline-flex; align-items: center; gap: 10px; color: var(--text); font-weight: 600; font-size: 15px; letter-spacing: 0.1px; }
.logo:hover { text-decoration: none; }
.logo-box {
  width: 26px; height: 26px; border: 1.5px solid var(--accent); color: var(--accent);
  font-family: var(--mono); font-size: 11px; font-weight: 700;
  display: inline-flex; align-items: center; justify-content: center;
}
.top-links { display: flex; align-items: center; gap: 16px; font-family: var(--mono); font-size: 12px; }
.top-links a { color: var(--muted); }
.top-links a:hover, .top-links a.active { color: var(--text); text-decoration: none; }
.top-links a.viewer-pill {
  color: var(--accent); border: 1px solid var(--accent); background: var(--accent-dim);
  padding: 3px 9px; border-radius: 2px; font-weight: 600;
}

.hdr-right { display: flex; align-items: center; gap: 8px; }
.search-trigger, .icon-btn {
  height: 30px; padding: 0 10px; background: var(--surface); color: var(--muted);
  border: 1px solid var(--border); border-radius: 2px; font-family: var(--mono); font-size: 11.5px;
  cursor: pointer; display: inline-flex; align-items: center; gap: 8px;
}
.search-trigger:hover, .icon-btn:hover { color: var(--text); border-color: var(--muted); text-decoration: none; }
.kbd { font-size: 10px; padding: 1px 4px; border: 1px solid var(--border); border-radius: 2px; color: var(--muted); }
.menu-btn { display: none; }

/* 3-Column Technical Manual Shell */
.shell {
  display: grid; grid-template-columns: 262px minmax(0, 1fr) 216px;
  max-width: 1440px; width: 100%; margin: 0 auto; flex: 1;
}
.shell.wide { grid-template-columns: 262px minmax(0, 1fr); }

.nav-side {
  border-right: 1px solid var(--border); padding: 22px 16px 40px;
  position: sticky; top: 54px; height: calc(100vh - 54px); overflow-y: auto;
  background: var(--bg);
}
.nav-group { margin-bottom: 20px; }
.nav-group-title {
  font-family: var(--mono); font-size: 10.5px; font-weight: 600; text-transform: uppercase;
  letter-spacing: 0.9px; color: var(--muted); padding: 0 8px 6px; border-bottom: 1px solid var(--border-subtle);
  margin-bottom: 6px;
}
.nav-list { list-style: none; display: flex; flex-direction: column; gap: 2px; }
.nav-link {
  display: flex; align-items: baseline; gap: 8px; padding: 5px 8px; border-radius: 2px;
  font-size: 13px; color: var(--text-body); line-height: 1.35;
}
.nav-link:hover { background: var(--bg-elev); color: var(--text); text-decoration: none; }
.nav-link.active { background: var(--accent-dim); color: var(--accent); font-weight: 600; }
.nav-idx { font-family: var(--mono); font-size: 11px; color: var(--muted); min-width: 20px; }
.nav-link.active .nav-idx { color: var(--accent); }

/* Main Content */
.content { padding: 34px 44px 72px; min-width: 0; }
.eyebrow {
  font-family: var(--mono); font-size: 11px; text-transform: uppercase; letter-spacing: 0.9px;
  color: var(--accent); margin-bottom: 8px; display: flex; align-items: center; gap: 10px;
}
.content h1 { font-size: 28px; line-height: 1.22; font-weight: 650; letter-spacing: -0.3px; color: var(--text); margin-bottom: 16px; }
.content h2 {
  font-size: 20px; line-height: 1.3; font-weight: 600; color: var(--text);
  margin: 38px 0 12px; padding-top: 14px; border-top: 1px solid var(--border-subtle);
}
.content h3 { font-size: 16px; line-height: 1.35; font-weight: 600; color: var(--text); margin: 26px 0 8px; }
.content h4 { font-size: 14px; font-family: var(--mono); color: var(--text); margin: 20px 0 6px; }
.hdr-anchor { opacity: 0; margin-left: 7px; font-family: var(--mono); font-size: 13px; color: var(--muted); font-weight: 400; }
h1:hover .hdr-anchor, h2:hover .hdr-anchor, h3:hover .hdr-anchor { opacity: 1; text-decoration: none; }

.content p { color: var(--text-body); margin-bottom: 14px; max-width: 78ch; }
.content strong { color: var(--text); font-weight: 600; }
.doc-list { color: var(--text-body); margin: 0 0 16px 20px; max-width: 78ch; }
.doc-list li { margin-bottom: 6px; }
.doc-list ul { margin: 6px 0 6px 18px; }
.doc-hr { border: none; border-top: 1px solid var(--border); margin: 30px 0; }

.doc-quote {
  border-left: 3px solid var(--accent); background: var(--bg-elev);
  padding: 11px 15px; margin: 16px 0; font-size: 13.5px; color: var(--text-body);
}
.doc-figure { margin: 20px 0; background: #07090c; border: 1px solid var(--border); padding: 12px; text-align: center; }
.doc-figure img { max-width: 100%; height: auto; display: block; margin: 0 auto; }

code {
  font-family: var(--mono); font-size: 0.87em; background: var(--bg-code);
  border: 1px solid var(--border-subtle); padding: 1px 5px; border-radius: 2px; color: var(--text);
}
.code-wrap { margin: 14px 0 18px; border: 1px solid var(--border); background: var(--bg-code); border-radius: 2px; overflow: hidden; }
.code-wrap.compact { margin: 8px 0; }
.code-hdr {
  display: flex; align-items: center; justify-content: space-between;
  padding: 4px 10px; background: var(--bg-elev); border-bottom: 1px solid var(--border);
  font-family: var(--mono); font-size: 10.5px; color: var(--muted);
}
.copy-btn {
  background: transparent; border: 1px solid var(--border); color: var(--muted);
  font-family: var(--mono); font-size: 10px; padding: 1px 7px; border-radius: 2px; cursor: pointer;
}
.copy-btn:hover { color: var(--text); border-color: var(--muted); }
pre { padding: 12px 14px; overflow-x: auto; font-family: var(--mono); font-size: 12.5px; line-height: 1.52; }
pre code { background: none; border: none; padding: 0; font-size: inherit; color: var(--text); }

/* Tabular Engineering Tables */
.table-scroll { overflow-x: auto; margin: 16px 0 22px; border: 1px solid var(--border); }
.doc-table { width: 100%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }
.doc-table th {
  background: var(--bg-elev); color: var(--text); font-family: var(--mono); font-size: 11.5px;
  font-weight: 600; text-align: left; padding: 8px 11px; border-bottom: 1px solid var(--border); white-space: nowrap;
}
.doc-table td { padding: 7px 11px; border-bottom: 1px solid var(--border-subtle); color: var(--text-body); vertical-align: top; }
.doc-table tr:last-child td { border-bottom: none; }
.doc-table tr:hover td { background: var(--bg-elev); }

.chk { font-family: var(--mono); font-size: 10.5px; padding: 1px 5px; border-radius: 2px; font-weight: 600; }
.chk.done { background: var(--green-dim); color: var(--green); border: 1px solid var(--green); }
.chk.todo { background: var(--accent-dim); color: var(--accent); border: 1px solid var(--accent); }

/* Right TOC */
.toc-side {
  padding: 26px 14px 40px 8px; position: sticky; top: 54px;
  height: calc(100vh - 54px); overflow-y: auto; border-left: 1px solid var(--border-subtle);
}
.toc-hdr { font-family: var(--mono); font-size: 10.5px; text-transform: uppercase; letter-spacing: 0.8px; color: var(--muted); margin-bottom: 8px; }
.toc-list { list-style: none; display: flex; flex-direction: column; gap: 4px; }
.toc-list a { display: block; font-size: 12px; line-height: 1.35; color: var(--muted); padding: 2px 0 2px 8px; border-left: 1.5px solid var(--border); }
.toc-list a.lvl-3 { padding-left: 16px; font-size: 11.5px; }
.toc-list a:hover { color: var(--text); text-decoration: none; border-left-color: var(--accent); }

/* Prev / Next Footer */
.pager {
  display: flex; justify-content: space-between; gap: 16px;
  margin-top: 48px; padding-top: 20px; border-top: 1px solid var(--border);
}
.pager a {
  flex: 1; max-width: 48%; padding: 11px 14px; border: 1px solid var(--border);
  background: var(--bg-elev); border-radius: 2px; display: flex; flex-direction: column; gap: 3px;
}
.pager a:hover { border-color: var(--accent); text-decoration: none; }
.pager-dir { font-family: var(--mono); font-size: 10.5px; color: var(--muted); text-transform: uppercase; }
.pager-lbl { font-size: 13.5px; font-weight: 600; color: var(--text); }

/* Landing Hero & Silicon Cards */
.hero-box {
  border: 1px solid var(--border); background: var(--bg-elev); padding: 26px 28px; margin-bottom: 28px;
}
.hero-lead { font-size: 16px; line-height: 1.58; color: var(--text-body); max-width: 76ch; margin-top: 8px; }
.hero-actions { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 18px; }
.cta {
  display: inline-flex; align-items: center; gap: 8px; height: 36px; padding: 0 15px;
  font-family: var(--mono); font-size: 12px; font-weight: 600; border-radius: 2px; border: 1px solid var(--border);
}
.cta.primary { background: var(--accent); color: #0b0e12; border-color: var(--accent); }
.cta.primary:hover { filter: brightness(1.06); text-decoration: none; }
.cta.secondary { background: var(--surface); color: var(--text); }
.cta.secondary:hover { border-color: var(--accent); text-decoration: none; }

.stat-strip {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(155px, 1fr));
  gap: 1px; background: var(--border); border: 1px solid var(--border); margin-bottom: 30px;
}
.stat-cell { background: var(--surface); padding: 12px 14px; }
.stat-k { font-family: var(--mono); font-size: 10.5px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.5px; }
.stat-v { font-family: var(--mono); font-size: 17px; font-weight: 650; color: var(--text); margin-top: 3px; font-variant-numeric: tabular-nums; }
.stat-v.green { color: var(--green); }
.stat-sub { font-family: var(--mono); font-size: 11px; color: var(--muted); margin-top: 2px; }

.die-showcase { display: grid; grid-template-columns: 1.35fr 0.9fr; gap: 16px; margin: 18px 0 28px; }
.die-card { border: 1px solid var(--border); background: #07090c; display: flex; flex-direction: column; }
.die-card-hdr {
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  padding: 9px 12px; background: var(--bg-elev); border-bottom: 1px solid var(--border);
  font-family: var(--mono); font-size: 11.5px;
}
.die-card-img { padding: 12px; flex: 1; display: flex; align-items: center; justify-content: center; min-height: 240px; }
.die-card-img img { max-width: 100%; max-height: 360px; height: auto; display: block; }
.die-card-ftr { padding: 9px 12px; border-top: 1px solid var(--border); font-size: 11.5px; color: var(--muted); background: var(--bg-elev); }

.stage-pipe {
  display: grid; grid-template-columns: repeat(5, 1fr); gap: 8px; margin: 16px 0 26px;
}
.stage-node {
  border: 1px solid var(--border); background: var(--surface); padding: 11px 12px;
  display: flex; flex-direction: column; justify-content: space-between; gap: 8px;
}
.stage-node:hover { border-color: var(--accent); text-decoration: none; }
.stage-num { font-family: var(--mono); font-size: 10.5px; color: var(--accent); }
.stage-title { font-weight: 600; font-size: 13.5px; color: var(--text); }
.stage-desc { font-size: 12px; color: var(--muted); line-height: 1.4; }
.stage-gate { font-family: var(--mono); font-size: 10.5px; color: var(--green); border-top: 1px solid var(--border-subtle); padding-top: 6px; }

/* Rule Filter Bar */
.filter-bar {
  display: flex; align-items: center; gap: 10px; margin: 14px 0;
  padding: 8px 12px; background: var(--bg-elev); border: 1px solid var(--border);
}
.filter-bar input {
  flex: 1; background: var(--surface); border: 1px solid var(--border); color: var(--text);
  font-family: var(--mono); font-size: 12.5px; padding: 6px 10px; border-radius: 2px;
}

/* Search Modal */
.search-backdrop {
  position: fixed; inset: 0; background: rgba(0,0,0,0.68); z-index: 80;
  display: none; align-items: flex-start; justify-content: center; padding: 9vh 16px;
}
.search-backdrop.open { display: flex; }
.search-box {
  width: 100%; max-width: 640px; background: var(--bg-elev); border: 1px solid var(--border);
  border-radius: 3px; overflow: hidden; box-shadow: 0 20px 50px rgba(0,0,0,0.5);
}
.search-input {
  width: 100%; padding: 13px 16px; background: var(--surface); border: none;
  border-bottom: 1px solid var(--border); color: var(--text); font-family: var(--mono); font-size: 13.5px; outline: none;
}
.search-results { max-height: 380px; overflow-y: auto; list-style: none; }
.search-results li a {
  display: block; padding: 10px 16px; border-bottom: 1px solid var(--border-subtle); color: var(--text);
}
.search-results li a:hover { background: var(--accent-dim); text-decoration: none; }
.sr-sec { font-family: var(--mono); font-size: 10.5px; color: var(--accent); text-transform: uppercase; }
.sr-title { font-weight: 600; font-size: 13.5px; margin-top: 1px; }
.sr-snip { font-size: 12px; color: var(--muted); margin-top: 2px; }

.site-ftr {
  border-top: 1px solid var(--border); padding: 18px 24px; background: var(--bg-elev);
  font-family: var(--mono); font-size: 11.5px; color: var(--muted);
  display: flex; justify-content: space-between; flex-wrap: wrap; gap: 12px;
}

@media (max-width: 1140px) {
  .shell { grid-template-columns: 244px minmax(0, 1fr); }
  .toc-side { display: none; }
  .die-showcase { grid-template-columns: 1fr; }
  .stage-pipe { grid-template-columns: 1fr 1fr; }
}
@media (max-width: 820px) {
  .shell, .shell.wide { grid-template-columns: 1fr; }
  .nav-side {
    display: none; position: fixed; top: 54px; left: 0; right: 0; bottom: 0; z-index: 60; height: auto;
  }
  .nav-side.open { display: block; }
  .menu-btn { display: inline-flex; }
  .top-links { display: none; }
  .content { padding: 22px 18px 54px; }
  .stage-pipe { grid-template-columns: 1fr; }
}
"""

SITE_JS = r"""
(function() {
  // Theme persistence
  const root = document.documentElement;
  const saved = localStorage.getItem("auto_eda_theme");
  if (saved) root.setAttribute("data-theme", saved);
  const themeBtn = document.getElementById("themeBtn");
  function syncThemeLabel() {
    if (themeBtn) themeBtn.textContent = root.getAttribute("data-theme") === "paper" ? "Dark" : "Paper";
  }
  syncThemeLabel();
  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      const next = root.getAttribute("data-theme") === "paper" ? "dark" : "paper";
      root.setAttribute("data-theme", next);
      localStorage.setItem("auto_eda_theme", next);
      syncThemeLabel();
    });
  }

  // Mobile nav drawer
  const menuBtn = document.getElementById("menuBtn");
  const navSide = document.getElementById("navSide");
  if (menuBtn && navSide) {
    menuBtn.addEventListener("click", () => navSide.classList.toggle("open"));
  }

  // Code copy buttons
  document.querySelectorAll(".copy-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      const code = btn.closest(".code-wrap").querySelector("code").innerText;
      navigator.clipboard.writeText(code).then(() => {
        const prev = btn.textContent;
        btn.textContent = "Copied";
        setTimeout(() => { btn.textContent = prev; }, 1200);
      });
    });
  });

  // Live symptom/rule filter on Hard Rules page
  const ruleFilter = document.getElementById("ruleFilterInput");
  if (ruleFilter) {
    ruleFilter.addEventListener("input", () => {
      const q = ruleFilter.value.trim().toLowerCase();
      document.querySelectorAll(".doc-table tbody tr").forEach(tr => {
        tr.style.display = (!q || tr.innerText.toLowerCase().includes(q)) ? "" : "none";
      });
    });
  }

  // Instant client-side search
  const modal = document.getElementById("searchBackdrop");
  const input = document.getElementById("searchInput");
  const list = document.getElementById("searchResults");
  const openBtn = document.getElementById("searchOpenBtn");
  let indexData = null;

  async function ensureIndex() {
    if (indexData) return indexData;
    const idxUrl = document.body.dataset.root + "assets/search_index.json";
    const resp = await fetch(idxUrl);
    indexData = await resp.json();
    return indexData;
  }

  function openSearch() {
    modal.classList.add("open");
    input.value = "";
    input.focus();
    ensureIndex().then(() => renderResults(""));
  }
  function closeSearch() { modal.classList.remove("open"); }

  async function renderResults(q) {
    const data = await ensureIndex();
    const rootPrefix = document.body.dataset.root;
    const terms = q.toLowerCase().split(/\s+/).filter(Boolean);
    const matches = data.filter(item => {
      if (!terms.length) return true;
      const hay = (item.title + " " + item.section + " " + item.body).toLowerCase();
      return terms.every(t => hay.includes(t));
    }).slice(0, 18);
    list.innerHTML = matches.map(m => `
      <li>
        <a href="${rootPrefix}${m.url}">
          <div class="sr-sec">${m.section}</div>
          <div class="sr-title">${m.title}</div>
          <div class="sr-snip">${m.snippet}</div>
        </a>
      </li>
    `).join("") || `<li style="padding:14px 16px;color:var(--muted);font-family:var(--mono);font-size:12px;">No matching entries.</li>`;
  }

  if (openBtn) openBtn.addEventListener("click", openSearch);
  if (modal) modal.addEventListener("click", (e) => { if (e.target === modal) closeSearch(); });
  if (input) input.addEventListener("input", () => renderResults(input.value));
  window.addEventListener("keydown", (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openSearch(); }
    else if (e.key === "/" && document.activeElement.tagName !== "INPUT") { e.preventDefault(); openSearch(); }
    else if (e.key === "Escape" && modal && modal.classList.contains("open")) closeSearch();
  });
})();
"""


def nav_groups() -> List[Tuple[str, List[Tuple[str, str, str]]]]:
    return [
        ("Overview & Silicon", [
            ("",   "index.html",                        "Overview & Benchmarks"),
            ("GDS", "viewer/index.html",                "14-Layer GDSII Explorer"),
            ("E1", "benchmarks/eyeriss-168pe.html",     "MIT Eyeriss (168-PE)"),
            ("E2", "benchmarks/tiny-systolic-npu.html", "Starter Systolic NPU"),
        ]),
        ("Technical Manual", [
            (num, dst, lbl) for num, _src, dst, lbl in MANUAL_PAGES
        ]),
        ("Reference", [
            ("R1", "reference/skills.html",        "Skills Runbook (11)"),
            ("R2", "reference/agents.html",        "Agent Specialists (7)"),
            ("R3", "reference/tools-and-mcp.html", "CLI Tools, MCP & Action"),
        ]),
    ]


def render_shell(
    out_rel: str,
    title: str,
    eyebrow: str,
    body_html: str,
    toc: List[Tuple[int, str, str]],
    prev_next: Tuple[Optional[Tuple[str, str]], Optional[Tuple[str, str]]] = (None, None),
    wide: bool = False,
) -> str:
    depth = len( [p for p in os.path.dirname(out_rel).split("/") if p] )
    root_prefix = "../" * depth if depth else "./"

    def rel(target: str) -> str:
        return os.path.relpath(target, os.path.dirname(out_rel) or ".").replace("\\", "/")

    nav_html: List[str] = []
    for gtitle, items in nav_groups():
        lis = []
        for idx_lbl, target, lbl in items:
            act = " active" if target == out_rel else ""
            idx_span = f'<span class="nav-idx">{html.escape(idx_lbl)}</span>' if idx_lbl else '<span class="nav-idx">&middot;</span>'
            lis.append(f'<li><a class="nav-link{act}" href="{html.escape(rel(target))}">{idx_span}<span>{html.escape(lbl)}</span></a></li>')
        nav_html.append(f'<div class="nav-group"><div class="nav-group-title">{html.escape(gtitle)}</div><ul class="nav-list">{"".join(lis)}</ul></div>')

    toc_html = ""
    if toc and not wide:
        tlis = [
            f'<li><a class="lvl-{lvl}" href="#{hid}">{html.escape(tlbl)}</a></li>'
            for lvl, hid, tlbl in toc
        ]
        toc_html = f'<aside class="toc-side"><div class="toc-hdr">On this page</div><ul class="toc-list">{"".join(tlis)}</ul></aside>'

    prev_item, next_item = prev_next
    pager_html = ""
    if prev_item or next_item:
        p_link = (
            f'<a href="{html.escape(rel(prev_item[0]))}"><span class="pager-dir">&larr; Previous</span>'
            f'<span class="pager-lbl">{html.escape(prev_item[1])}</span></a>'
            if prev_item else '<span></span>'
        )
        n_link = (
            f'<a href="{html.escape(rel(next_item[0]))}" style="text-align:right;margin-left:auto;">'
            f'<span class="pager-dir">Next &rarr;</span>'
            f'<span class="pager-lbl">{html.escape(next_item[1])}</span></a>'
            if next_item else ''
        )
        pager_html = f'<nav class="pager">{p_link}{n_link}</nav>'

    shell_cls = "shell wide" if (wide or not toc) else "shell"
    eyebrow_html = f'<div class="eyebrow">{html.escape(eyebrow)}</div>' if eyebrow else ""

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} — Auto-EDA</title>
<meta name="description" content="Auto-EDA: Agentic RTL to 0-DRC GDSII physical-design workflow on Yosys, OpenROAD, and KLayout.">
<link rel="stylesheet" href="{html.escape(rel('assets/site.css'))}">
</head>
<body data-root="{root_prefix}">
<header class="site-hdr">
  <div class="hdr-left">
    <button class="icon-btn menu-btn" id="menuBtn" type="button">Menu</button>
    <a class="logo" href="{html.escape(rel('index.html'))}">
      <span class="logo-box">AE</span>
      <span>Auto-EDA</span>
    </a>
    <nav class="top-links">
      <a href="{html.escape(rel('manual/00-philosophy.html'))}">Manual</a>
      <a href="{html.escape(rel('manual/07-worked-example.html'))}">Walkthrough</a>
      <a href="{html.escape(rel('benchmarks/eyeriss-168pe.html'))}">Eyeriss 168-PE</a>
      <a href="{html.escape(rel('manual/08-related-work.html'))}">References</a>
      <a href="{html.escape(rel('reference/skills.html'))}">Skills &amp; MCP</a>
      <a class="viewer-pill" href="{html.escape(rel('viewer/index.html'))}">Live 14-Layer GDSII</a>
    </nav>
  </div>
  <div class="hdr-right">
    <button class="search-trigger" id="searchOpenBtn" type="button">
      <span>Search rules, errors, skills...</span><span class="kbd">/</span>
    </button>
    <button class="icon-btn" id="themeBtn" type="button" title="Toggle Dark / Paper theme">Paper</button>
    <a class="icon-btn" href="{GITHUB_REPO}" target="_blank" rel="noopener">GitHub &nearr;</a>
  </div>
</header>

<div class="{shell_cls}">
  <aside class="nav-side" id="navSide">
    {"".join(nav_html)}
  </aside>
  <main class="content">
    {eyebrow_html}
    {body_html}
    {pager_html}
  </main>
  {toc_html}
</div>

<footer class="site-ftr">
  <span>Auto-EDA &mdash; Copyright &copy; 2026 Amir Ghazizadeh (Attribution License)</span>
  <span>Built from verified OpenROAD / KLayout signoff artifacts &middot; <a href="{GITHUB_REPO}" target="_blank" rel="noopener">github.com/amir-ghz/Auto-EDA</a></span>
</footer>

<div class="search-backdrop" id="searchBackdrop">
  <div class="search-box">
    <input class="search-input" id="searchInput" type="text" placeholder="Search error codes (PDN-0179, MPL-0020, GRT-0118), hard rules, skills, or scripts...">
    <ul class="search-results" id="searchResults"></ul>
  </div>
</div>

<script src="{html.escape(rel('assets/site.js'))}"></script>
</body>
</html>
"""


def write_page(site_dir: str, rel_path: str, content: str) -> None:
    full = os.path.join(site_dir, rel_path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w", encoding="utf-8") as f:
        f.write(content)


def add_search_entries(
    search_idx: List[Dict[str, str]],
    section: str,
    url: str,
    page_title: str,
    raw_md: str,
) -> None:
    _, body = strip_frontmatter(raw_md)
    chunks = re.split(r"(?m)^##+\s+", body)
    first_snip = re.sub(r"\s+", " ", re.sub(r"[`#*|\[\]]", " ", chunks[0]))[:180].strip()
    search_idx.append({
        "section": section,
        "title": page_title,
        "url": url,
        "snippet": first_snip,
        "body": body[:2400],
    })
    for ch in chunks[1:]:
        lines = ch.splitlines()
        if not lines:
            continue
        htitle = lines[0].strip()
        hid = slugify(htitle)
        rest = " ".join(lines[1:])
        snip = re.sub(r"\s+", " ", re.sub(r"[`#*|\[\]]", " ", rest))[:175].strip()
        search_idx.append({
            "section": f"{section} · {page_title}",
            "title": re.sub(r"`([^`]*)`", r"\1", htitle),
            "url": f"{url}#{hid}",
            "snippet": snip,
            "body": (htitle + " " + rest)[:1600],
        })


def build_landing_page(eyeriss_table_html: str) -> Tuple[str, List[Tuple[int, str, str]]]:
    body = f"""
<div class="hero-box">
  <div class="eyebrow">Open-Source Agentic Physical Design &middot; Yosys + OpenROAD + KLayout</div>
  <h1 style="margin-bottom:10px;">Synthesizable RTL to 0-DRC GDSII &mdash; Operated End-to-End by an AI Coding Agent</h1>
  <p class="hero-lead">
    Auto-EDA packages 11 physical-design procedures (<code>SKILL.md</code>), 7 specialist agent roles,
    13 empirically earned DRC/PDN/congestion rules, and 16 deterministic CLI &amp; MCP tools around the
    free silicon stack &mdash; closing everything from a 2.5-minute starter NPU to a 195-macro
    replication of MIT Eyeriss within <strong>&minus;0.18%</strong> of published JSSC 2017 core area.
  </p>
  <div class="hero-actions">
    <a class="cta primary" href="viewer/index.html">Explore 14-Layer GDSII in Browser &rarr;</a>
    <a class="cta secondary" href="manual/07-worked-example.html">End-to-End Walkthrough</a>
    <a class="cta secondary" href="https://codespaces.new/amir-ghz/Auto-EDA?quickstart=1" target="_blank" rel="noopener">1-Click Codespaces &nearr;</a>
    <a class="cta secondary" href="manual/08-related-work.html">Related Work &amp; Citations</a>
  </div>
</div>

<div class="stat-strip">
  <div class="stat-cell">
    <div class="stat-k">Flagship Replication</div>
    <div class="stat-v">195 Macros</div>
    <div class="stat-sub">168 PEs + 27 SRAMs (108 KB)</div>
  </div>
  <div class="stat-cell">
    <div class="stat-k">Core Area vs. JSSC'17</div>
    <div class="stat-v green">&minus;0.18%</div>
    <div class="stat-sub">5.861 mm&sup2; @45nm (12.23 @65nm-eq)</div>
  </div>
  <div class="stat-cell">
    <div class="stat-k">Logic Gate Delta</div>
    <div class="stat-v">+1.51%</div>
    <div class="stat-sub">1,880k vs. 1,852k NAND2-eq</div>
  </div>
  <div class="stat-cell">
    <div class="stat-k">Post-Route Clock</div>
    <div class="stat-v">211.6 / 280 MHz</div>
    <div class="stat-sub">vs. 200 MHz nominal target</div>
  </div>
  <div class="stat-cell">
    <div class="stat-k">Signoff Routing DRC</div>
    <div class="stat-v green">0 Violations</div>
    <div class="stat-sub">SHA-256 audited (verify_signoff.py)</div>
  </div>
</div>

<h2 id="verified-silicon-layouts">Verified Routed GDSII Layouts<a class="hdr-anchor" href="#verified-silicon-layouts">#</a></h2>
<p>
  Every figure and interactive mask bundle in Auto-EDA is rendered directly from the routed signoff
  <code>6_final.gds</code> database via <a href="reference/tools-and-mcp.html"><code>render_die_shot.py</code></a>,
  paired with an explicit disclosure separating real routed geometry from representative black-box SRAM textures.
</p>

<div class="die-showcase">
  <div class="die-card">
    <div class="die-card-hdr">
      <span><strong>eyeriss_top</strong> &middot; 2,945 &times; 2,072 &micro;m (195 macros, 0 DRC)</span>
      <a href="viewer/index.html?design=eyeriss_168pe">Open in 14-Layer Viewer &rarr;</a>
    </div>
    <div class="die-card-img">
      <a href="viewer/index.html?design=eyeriss_168pe">
        <img src="assets/images/eyeriss_168pe_die_labeled.png" alt="MIT Eyeriss 168-PE 45nm routed GDS die shot">
      </a>
    </div>
    <div class="die-card-ftr">
      MIT Eyeriss architecture (IEEE JSSC 2017): 12&times;14 Row-Stationary hardened PEs, 108 KB GLB, 64-bit RLC, 211.62 MHz.
    </div>
  </div>
  <div class="die-card">
    <div class="die-card-hdr">
      <span><strong>tiny_systolic_npu</strong> &middot; 540 &times; 720 &micro;m (12 macros, 0 DRC)</span>
      <a href="viewer/index.html?design=tiny_systolic_npu">Open in 14-Layer Viewer &rarr;</a>
    </div>
    <div class="die-card-img">
      <a href="viewer/index.html?design=tiny_systolic_npu">
        <img src="assets/images/tiny_systolic_npu_die_labeled.png" alt="Tiny Systolic NPU 45nm routed GDS die shot">
      </a>
    </div>
    <div class="die-card-ftr">
      ~2.5-minute starter NPU: 2&times;2 hardened INT8 systolic PE tiles + 8 KB dual-band SRAMs, 928.45 MHz @ 45 nm.
    </div>
  </div>
</div>

<h2 id="benchmark-eyeriss">Head-to-Head vs. MIT Eyeriss (IEEE JSSC 2017, Table II)<a class="hdr-anchor" href="#benchmark-eyeriss">#</a></h2>
<p>
  Per the <a href="manual/05-area-methodology.html">Honesty Doctrine</a>, measured FreePDK45 signoff numbers are
  reported first and kept strictly separate from geometric (65/45)<sup>2</sup> = 2.0864&times; node normalization.
  Full RTL, configs, and convergence logs live in <a href="benchmarks/eyeriss-168pe.html">MIT Eyeriss Replication</a>.
</p>
{eyeriss_table_html}
<blockquote class="doc-quote">
  <strong>Reference baseline:</strong> Y.-H. Chen, T. Krishna, J. S. Emer, and V. Sze,
  <em>&ldquo;Eyeriss: An Energy-Efficient Reconfigurable Accelerator for Deep Convolutional Neural Networks,&rdquo;</em>
  <strong>IEEE Journal of Solid-State Circuits (JSSC)</strong>, vol. 52, no. 1, pp. 127&ndash;138, Jan. 2017
  (<a href="https://doi.org/10.1109/JSSC.2016.2616357" target="_blank" rel="noopener">DOI: 10.1109/JSSC.2016.2616357</a>);
  Row-Stationary architecture introduced in <strong>ACM/IEEE ISCA 2016</strong>, pp. 367&ndash;379
  (<a href="https://doi.org/10.1145/3007787.3001177" target="_blank" rel="noopener">DOI: 10.1145/3007787.3001177</a>).
  See <a href="manual/08-related-work.html">Chapter 08 &mdash; Related Work &amp; References</a> for full toolchain and agentic-EDA citations.
</blockquote>

<h2 id="five-stage-pipeline">The 5-Stage Hierarchical Pipeline &amp; Gates<a class="hdr-anchor" href="#five-stage-pipeline">#</a></h2>
<p>
  Blocks harden independently into reusable <code>.lef</code> + <code>.lib</code> + <code>.gds</code> abstracts
  before top-level chip assembly. Each stage terminates at an explicit verification gate:
</p>

<div class="stage-pipe">
  <a class="stage-node" href="reference/skills.html#skill-rtl-verify">
    <div>
      <div class="stage-num">STAGE 01</div>
      <div class="stage-title">RTL Verify &amp; SRAM Plan</div>
      <div class="stage-desc">Bit-exact <code>iverilog</code> golden check, workload VCD dump, and halo-aware SRAM banking.</div>
    </div>
    <div class="stage-gate">plan_srams.py &middot; iverilog</div>
  </a>
  <a class="stage-node" href="reference/skills.html#skill-block-harden">
    <div>
      <div class="stage-num">STAGE 02</div>
      <div class="stage-title">Parallel Block Harden</div>
      <div class="stage-desc">ORFS synth&rarr;route&rarr;abstract with <code>M6</code>/<code>M7</code> layer ceiling so chip PDN owns upper metals.</div>
    </div>
    <div class="stage-gate">Gate G1: verify_obs_treaty.py</div>
  </a>
  <a class="stage-node" href="reference/skills.html#skill-chip-assemble">
    <div>
      <div class="stage-num">STAGE 03</div>
      <div class="stage-title">Packed Chip Assemble</div>
      <div class="stage-desc">Config-driven placement, escape-channel packing, Rule-11 sliver check, and Rule-12 <code>tapcell</code> hook.</div>
    </div>
    <div class="stage-gate">Gate G2: gen_macro_placement.py</div>
  </a>
  <a class="stage-node" href="reference/skills.html#skill-congestion-doctor">
    <div>
      <div class="stage-num">STAGE 04</div>
      <div class="stage-title">Route &amp; ASHA Brackets</div>
      <div class="stage-desc">Concurrent P&amp;R brackets across cores, spatial DRC clustering, and <code>.odb</code> checkpoint branching.</div>
    </div>
    <div class="stage-gate">Gate G3: 0 DRC (orfs_digest.py)</div>
  </a>
  <a class="stage-node" href="reference/skills.html#skill-area-audit">
    <div>
      <div class="stage-num">STAGE 05</div>
      <div class="stage-title">Signoff Audit &amp; Figure</div>
      <div class="stage-desc">Out-of-band SHA-256 audit, <code>VCD+SPEF</code> power, <code>booktabs</code> LaTeX, and 14-mask die shot.</div>
    </div>
    <div class="stage-gate">Gates G4&ndash;G5: verify_signoff.py</div>
  </a>
</div>

<h2 id="quickstart">Quickstart &amp; Multi-Harness Setup<a class="hdr-anchor" href="#quickstart">#</a></h2>
<div class="code-wrap">
  <div class="code-hdr"><span class="code-lang">bash</span><button class="copy-btn" type="button">Copy</button></div>
  <pre><code>git clone https://github.com/amir-ghz/Auto-EDA.git
cd Auto-EDA

# 1. Verify container + simulator stack and extract patched ORFS Makefile tree
bash scripts/bootstrap_toolchain.sh --check --sif /path/to/orfs.sif

# 2. Run the 2.5-minute 45 nm starter NPU end-to-end (RTL -> 0-DRC GDS -> Cert -> Die Shot)
ORFS_SIF=/path/to/orfs.sif bash examples/tiny_systolic_npu/build_all.sh

# 3. Reproduce the full 195-macro 168-PE MIT Eyeriss replication
ORFS_SIF=/path/to/orfs.sif NUM_CORES=128 bash examples/eyeriss_168pe/build_all.sh

# 4. Render a photorealistic die shot standalone from ANY routed GDSII (NanGate45/ASAP7/Sky130/GF180/IHP)
python3 scripts/render_die_shot.py my_chip.gds -o fig_die.png --pdk sky130 --palette nv-dark</code></pre>
</div>
<p>
  <strong>Agent Harnesses:</strong> Load natively as a Claude Code plugin
  (<a href="{GITHUB_BLOB}/.claude-plugin/plugin.json" target="_blank" rel="noopener"><code>.claude-plugin/plugin.json</code></a>),
  auto-discover via <a href="{GITHUB_BLOB}/AGENTS.md" target="_blank" rel="noopener"><code>AGENTS.md</code></a> in
  Codex CLI, Cursor, Gemini CLI, or Antigravity, or register the zero-dependency stdio MCP server
  (<code>python3 scripts/auto_eda_mcp.py</code>).
</p>
"""
    toc = [
        (2, "verified-silicon-layouts", "Verified Routed GDSII Layouts"),
        (2, "benchmark-eyeriss", "Head-to-Head vs. MIT Eyeriss"),
        (2, "five-stage-pipeline", "5-Stage Pipeline & Gates"),
        (2, "quickstart", "Quickstart & Harnesses"),
    ]
    return body, toc


def build_site(out_dir: str) -> None:
    if os.path.exists(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(os.path.join(out_dir, "assets", "images"), exist_ok=True)

    # Touch .nojekyll (and intentionally NEVER create a CNAME so personal sites are untouched)
    open(os.path.join(out_dir, ".nojekyll"), "w").close()
    write_page(out_dir, "assets/site.css", SITE_CSS.strip() + "\n")
    write_page(out_dir, "assets/site.js", SITE_JS.strip() + "\n")

    # Copy die-shot PNGs
    for img in ("eyeriss_168pe_die_labeled.png", "tiny_systolic_npu_die_labeled.png"):
        src_img = os.path.join(REPO_ROOT, "docs", "assets", img)
        if os.path.isfile(src_img):
            shutil.copy2(src_img, os.path.join(out_dir, "assets", "images", img))

    # Emit interactive 14-layer GDSII viewer under site/viewer/
    viewer_script = os.path.join(REPO_ROOT, "scripts", "export_web_viewer.py")
    bundle_root = os.path.join(REPO_ROOT, "docs", "viewer_data")
    subprocess.run(
        [sys.executable, viewer_script, "--bundle-root", bundle_root, "--emit-viewer", os.path.join(out_dir, "viewer")],
        check=True,
    )

    search_idx: List[Dict[str, str]] = []

    # Extract Eyeriss Table II HTML from examples/eyeriss_168pe/README.md for landing page reuse
    ey_readme = open(os.path.join(REPO_ROOT, "examples/eyeriss_168pe/README.md"), "r", encoding="utf-8").read()
    m_tbl = re.search(r"(\| Metric \|.*?\n(?:\|.*?\n)+)", ey_readme)
    ey_table_html, _ = render_markdown(m_tbl.group(1) if m_tbl else "", "examples/eyeriss_168pe", "index.html")

    # 1. Landing Page
    land_html, land_toc = build_landing_page(ey_table_html)
    write_page(
        out_dir,
        "index.html",
        render_shell(
            "index.html",
            "Agentic RTL-to-GDSII Physical Design",
            "",
            land_html,
            land_toc,
            prev_next=(None, ("manual/00-philosophy.html", "00 — Philosophy & Gates")),
        ),
    )
    search_idx.append({
        "section": "Overview",
        "title": "Auto-EDA — Agentic RTL-to-0-DRC GDSII Physical Design",
        "url": "index.html",
        "snippet": "Open-source methodology, 11 skills, 13 hard rules, 16 CLI/MCP tools, and 195-macro MIT Eyeriss replication (-0.18% area vs JSSC 2017).",
        "body": "Auto-EDA MIT Eyeriss 168-PE tiny_systolic_npu Yosys OpenROAD KLayout 0 DRC FreePDK45 ASAP7 Sky130 GF180 IHP-SG13G2",
    })
    search_idx.append({
        "section": "Interactive Tool",
        "title": "14-Layer WebGL/Canvas GDSII Silicon Mask Explorer",
        "url": "viewer/index.html",
        "snippet": "Inspect real routed active, poly, via1, and metal1..metal10 masks for MIT Eyeriss (195 macros) and Starter Systolic NPU (12 macros).",
        "body": "interactive die viewer GDSII metal6 metal7 Rule 13 ruler macro coordinates signoff certificate",
    })

    # 2. Manual Chapters (00 .. 07)
    for idx, (num, src_rel, dst_rel, short_lbl) in enumerate(MANUAL_PAGES):
        raw_md = open(os.path.join(REPO_ROOT, src_rel), "r", encoding="utf-8").read()
        ch_html, ch_toc = render_markdown(raw_md, os.path.dirname(src_rel), dst_rel)
        if num == "03":
            filter_widget = (
                '<div class="filter-bar">'
                '<span style="font-family:var(--mono);font-size:11.5px;color:var(--accent);">Filter Symptom Table:</span>'
                '<input id="ruleFilterInput" type="text" placeholder="Type error code or keyword (e.g. PDN-0179, M6, tapcell, MPL-0020, GRT-0118)...">'
                '</div>'
            )
            ch_html = ch_html.replace('<div class="table-scroll">', filter_widget + '<div class="table-scroll">', 1)

        prev_link = ("index.html", "Overview & Benchmarks") if idx == 0 else (MANUAL_PAGES[idx - 1][2], f"{MANUAL_PAGES[idx - 1][0]} — {MANUAL_PAGES[idx - 1][3]}")
        next_link = (MANUAL_PAGES[idx + 1][2], f"{MANUAL_PAGES[idx + 1][0]} — {MANUAL_PAGES[idx + 1][3]}") if idx + 1 < len(MANUAL_PAGES) else ("benchmarks/eyeriss-168pe.html", "Benchmark: MIT Eyeriss (168-PE)")
        write_page(
            out_dir,
            dst_rel,
            render_shell(dst_rel, f"{num} — {short_lbl}", f"Technical Manual · Chapter {num}", ch_html, ch_toc, (prev_link, next_link)),
        )
        add_search_entries(search_idx, f"Chapter {num}", dst_rel, short_lbl, raw_md)

    # 3. Benchmark Pages
    ey_cert = open(os.path.join(REPO_ROOT, "examples/eyeriss_168pe/SIGNOFF_CERTIFICATE.md"), "r", encoding="utf-8").read()
    ey_iter = open(os.path.join(REPO_ROOT, "examples/eyeriss_168pe/ITERATION_LOG.md"), "r", encoding="utf-8").read()
    ey_combined = (
        ey_readme
        + "\n\n---\n\n## Signoff Certificate\n\n"
        + re.sub(r"^#\s+.*\n", "", ey_cert)
        + "\n\n---\n\n## Autonomous Convergence Log\n\n"
        + re.sub(r"^#\s+.*\n", "", ey_iter)
    )
    ey_html, ey_toc = render_markdown(ey_combined, "examples/eyeriss_168pe", "benchmarks/eyeriss-168pe.html")
    ey_banner = (
        '<p><a class="cta primary" href="../viewer/index.html?design=eyeriss_168pe">'
        'Inspect Routed 195-Macro GDSII in 14-Layer Explorer &rarr;</a></p>'
    )
    ey_html = ey_html.replace("</h1>", "</h1>\n" + ey_banner, 1)
    write_page(
        out_dir,
        "benchmarks/eyeriss-168pe.html",
        render_shell(
            "benchmarks/eyeriss-168pe.html",
            "MIT Eyeriss (168-PE) Replication",
            "Verified Benchmark · IEEE JSSC 2017",
            ey_html,
            ey_toc,
            (("manual/08-related-work.html", "08 — Related Work & References"), ("benchmarks/tiny-systolic-npu.html", "Starter Systolic NPU")),
        ),
    )
    add_search_entries(search_idx, "Benchmark", "benchmarks/eyeriss-168pe.html", "MIT Eyeriss 168-PE Replication", ey_combined)

    npu_readme = open(os.path.join(REPO_ROOT, "examples/tiny_systolic_npu/README.md"), "r", encoding="utf-8").read()
    npu_md = (
        npu_readme
        + '\n\n<p align="center">\n  <img src="../../docs/assets/tiny_systolic_npu_die_labeled.png" width="540" alt="tiny_systolic_npu routed 45nm GDS die plot">\n</p>\n'
    )
    npu_html, npu_toc = render_markdown(npu_md, "examples/tiny_systolic_npu", "benchmarks/tiny-systolic-npu.html")
    npu_banner = (
        '<p><a class="cta primary" href="../viewer/index.html?design=tiny_systolic_npu">'
        'Inspect Routed 12-Macro GDSII in 14-Layer Explorer &rarr;</a></p>'
    )
    npu_html = npu_html.replace("</h1>", "</h1>\n" + npu_banner, 1)
    write_page(
        out_dir,
        "benchmarks/tiny-systolic-npu.html",
        render_shell(
            "benchmarks/tiny-systolic-npu.html",
            "Starter 45 nm Systolic NPU",
            "Verified Benchmark · 2.5-Minute Quickstart",
            npu_html,
            npu_toc,
            (("benchmarks/eyeriss-168pe.html", "MIT Eyeriss (168-PE)"), ("reference/skills.html", "Skills Runbook (11)")),
        ),
    )
    add_search_entries(search_idx, "Benchmark", "benchmarks/tiny-systolic-npu.html", "Starter Systolic NPU", npu_readme)

    # 4. Reference: 11 Skills
    skill_sections: List[str] = [
        "<h1>Skills Runbook (11 Procedures)</h1>",
        "<p>Each skill is a portable <code>SKILL.md</code> procedure under <code>skills/&lt;name&gt;/SKILL.md</code> invoked automatically by Claude Code, Codex, Cursor, and Antigravity — or followed directly as an operator checklist.</p>",
    ]
    skill_toc: List[Tuple[int, str, str]] = []
    for sk in SKILL_ORDER:
        sk_path = os.path.join(REPO_ROOT, "skills", sk, "SKILL.md")
        raw = open(sk_path, "r", encoding="utf-8").read()
        meta, body = strip_frontmatter(raw)
        body = re.sub(r"^#\s+Skill:\s*\S+\s*\n+", "", body)
        sec_id = f"skill-{sk}"
        skill_toc.append((2, sec_id, sk))
        sub_html, _ = render_markdown(body, f"skills/{sk}", "reference/skills.html", id_prefix=f"{sk}-")
        desc = html.escape(meta.get("description", ""))
        skill_sections.append(
            f'<h2 id="{sec_id}"><code>{html.escape(sk)}</code> '
            f'<a style="font-size:12px;font-family:var(--mono);font-weight:400;margin-left:8px;" href="{GITHUB_BLOB}/skills/{sk}/SKILL.md" target="_blank" rel="noopener">[source &nearr;]</a>'
            f'<a class="hdr-anchor" href="#{sec_id}">#</a></h2>'
            + (f'<blockquote class="doc-quote">{desc}</blockquote>' if desc else "")
            + sub_html
        )
        add_search_entries(search_idx, "Skill", f"reference/skills.html#{sec_id}", f"Skill: {sk}", body)
    write_page(
        out_dir,
        "reference/skills.html",
        render_shell(
            "reference/skills.html",
            "Skills Runbook (11)",
            "Reference · Reusable Procedures",
            "\n".join(skill_sections),
            skill_toc,
            (("benchmarks/tiny-systolic-npu.html", "Starter Systolic NPU"), ("reference/agents.html", "Agent Specialists (7)")),
        ),
    )

    # 5. Reference: 7 Specialist Agents
    agent_sections: List[str] = [
        "<h1>Specialist Agent Roster (7 Roles)</h1>",
        "<p>Auto-EDA separates orchestration from execution: <code>eda-orchestrator</code> owns the standing plan and Gates <code>G1&ndash;G5</code>, spawning bounded specialists for RTL verification, parallel P&amp;R trials, congestion recovery, baseline extraction, area normalization, and GDSII rendering.</p>",
    ]
    agent_toc: List[Tuple[int, str, str]] = []
    for ag in AGENT_ORDER:
        ag_path = os.path.join(REPO_ROOT, "agents", f"{ag}.md")
        raw = open(ag_path, "r", encoding="utf-8").read()
        meta, body = strip_frontmatter(raw)
        body = re.sub(r"^#\s+.*\n+", "", body)
        sec_id = f"agent-{ag}"
        agent_toc.append((2, sec_id, ag))
        sub_html, _ = render_markdown(body, "agents", "reference/agents.html", id_prefix=f"{ag}-")
        agent_sections.append(
            f'<h2 id="{sec_id}"><code>{html.escape(ag)}</code> '
            f'<a style="font-size:12px;font-family:var(--mono);font-weight:400;margin-left:8px;" href="{GITHUB_BLOB}/agents/{ag}.md" target="_blank" rel="noopener">[source &nearr;]</a>'
            f'<a class="hdr-anchor" href="#{sec_id}">#</a></h2>'
            + sub_html
        )
        add_search_entries(search_idx, "Agent", f"reference/agents.html#{sec_id}", f"Agent: {ag}", body)
    write_page(
        out_dir,
        "reference/agents.html",
        render_shell(
            "reference/agents.html",
            "Specialist Agent Roster (7)",
            "Reference · Multi-Agent Roles",
            "\n".join(agent_sections),
            agent_toc,
            (("reference/skills.html", "Skills Runbook (11)"), ("reference/tools-and-mcp.html", "CLI Tools, MCP & Action")),
        ),
    )

    # 6. Reference: CLI Tools, MCP Server, & Reusable GitHub Action
    agents_md = open(os.path.join(REPO_ROOT, "AGENTS.md"), "r", encoding="utf-8").read()
    tools_extra_md = """

---

## Zero-Dependency Stdio MCP Server (`scripts/auto_eda_mcp.py`)

Any Model Context Protocol client (Claude Code, Claude Desktop, Cursor, Codex CLI, Gemini CLI, Antigravity)
can invoke Auto-EDA's deterministic scripts as structured JSON-RPC 2.0 tools with zero `pip` packages:

```json
{
  "mcpServers": {
    "auto-eda": {
      "command": "python3",
      "args": ["/path/to/Auto-EDA/scripts/auto_eda_mcp.py"]
    }
  }
}
```

Verify protocol dispatch locally at any time:

```bash
python3 scripts/auto_eda_mcp.py --self-test
# MCP self-test PASS: 10 tools verified.
```

---

## GitHub Action: Die Shot (`amir-ghz/Auto-EDA@main`)

Render a photorealistic multi-layer GDSII die plot + mandatory Honesty Disclosure summary in any
OpenROAD, OpenLane, LibreLane, or TinyTapeout pull request (`nangate45`, `asap7`, `sky130`, `gf180`, `ihp-sg13g2`):

```yaml
- name: Render GDSII Die Shot
  uses: amir-ghz/Auto-EDA@main
  with:
    gds: results/6_final.gds
    output: reports/fig_die.png
    pdk: sky130
    palette: nv-dark
    density-fill: "true"
    seal-ring: "true"
```
"""
    tools_html, tools_toc = render_markdown(agents_md + tools_extra_md, "", "reference/tools-and-mcp.html")
    write_page(
        out_dir,
        "reference/tools-and-mcp.html",
        render_shell(
            "reference/tools-and-mcp.html",
            "CLI Tools, MCP Server & GitHub Action",
            "Reference · Deterministic Tooling",
            tools_html,
            tools_toc,
            (("reference/agents.html", "Agent Specialists (7)"), None),
        ),
    )
    add_search_entries(search_idx, "Tooling & MCP", "reference/tools-and-mcp.html", "CLI Tools, MCP & GitHub Action", agents_md + tools_extra_md)

    write_page(out_dir, "assets/search_index.json", json.dumps(search_idx, indent=2))
    print(f"Built Auto-EDA documentation site -> {out_dir} ({len(search_idx)} searchable sections)")


def verify_site(out_dir: str) -> None:
    """Assert zero broken relative links/assets, zero root-relative '/' leaks, and no CNAME."""
    assert os.path.isfile(os.path.join(out_dir, ".nojekyll")), "Missing .nojekyll"
    assert not os.path.exists(os.path.join(out_dir, "CNAME")), "CNAME must not exist on Project Pages"
    html_files: List[str] = []
    for r, _dirs, files in os.walk(out_dir):
        for f in files:
            if f.endswith(".html"):
                html_files.append(os.path.join(r, f))
    assert len(html_files) >= 14, f"Expected >= 14 HTML pages, got {len(html_files)}"

    attr_pat = re.compile(r'(?:href|src)="([^"]+)"')
    errors: List[str] = []
    for hp in html_files:
        txt = open(hp, "r", encoding="utf-8").read()
        rel_hp = os.path.relpath(hp, out_dir)
        for m in attr_pat.finditer(txt):
            url = html.unescape(m.group(1))
            if url.startswith(("http://", "https://", "mailto:", "#", "data:")):
                continue
            if url.startswith("/"):
                errors.append(f"{rel_hp}: root-relative URL '{url}' breaks /Auto-EDA/ subpath")
                continue
            clean = url.split("#", 1)[0].split("?", 1)[0]
            if not clean:
                continue
            target = os.path.normpath(os.path.join(os.path.dirname(hp), clean))
            if os.path.isdir(target):
                target = os.path.join(target, "index.html")
            if not os.path.isfile(target):
                errors.append(f"{rel_hp}: broken relative target '{url}' -> {target}")
    if errors:
        for e in errors[:20]:
            print("VERIFY ERROR:", e, file=sys.stderr)
        raise SystemExit(f"FATAL: {len(errors)} site verification error(s)")
    print(f"Site verification PASS: {len(html_files)} HTML pages, 0 broken relative links, 0 root-path leaks, no CNAME.")


def main() -> int:
    ap = argparse.ArgumentParser(description="Build the static Auto-EDA documentation website.")
    ap.add_argument("--out", default=os.path.join(REPO_ROOT, "site"), help="Output directory (default: site/)")
    ap.add_argument("--verify", action="store_true", help="Verify all internal links, assets, and subpath safety")
    a = ap.parse_args()
    out_abs = os.path.abspath(a.out)
    build_site(out_abs)
    if a.verify:
        verify_site(out_abs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
