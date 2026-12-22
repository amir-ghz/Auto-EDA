#!/usr/bin/env python3
"""build_docs_site.py — zero-dependency static documentation builder for Auto-EDA.

Compiles the repository's Markdown (docs/PRIMER.md, docs/GLOSSARY.md, docs/00..09, the two
example READMEs, skills/*/SKILL.md, agents/*.md, AGENTS.md) plus a generated Quickstart page and
the interactive layer viewer (scripts/export_web_viewer.py) into a static site under site/.

Site structure (sidebar and prev/next pager follow this reading order):
  Start here      Overview (landing) · New to chip design? · Quickstart · Glossary
  Examples        Starter NPU · MIT Eyeriss replication · Interactive chip viewer
  Learn the flow  00 .. 07, 09 (the technical manual)
  Reference       Skills · Agents · Tools, MCP and GitHub Action · Related work and citations

Guarantees:
  * Every URL is relative, so the site works under /Auto-EDA/ (GitHub Project Pages), any other
    subpath, or localhost. No CNAME is ever written.
  * No external fonts, CDNs, or trackers: system font stacks, embedded CSS/JS, offline search
    (press / or Ctrl+K) over pages, sections, and glossary terms.
  * Optional inputs (PRIMER.md, GLOSSARY.md, 09_HOW_IT_WORKS.md) are used when present and
    silently skipped when missing.

Usage:
  python3 scripts/build_docs_site.py --out site --verify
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
GITHUB_REPO = "https://github.com/amir-ghz/Auto-EDA"
GITHUB_BLOB = GITHUB_REPO + "/blob/main"
GITHUB_TREE = GITHUB_REPO + "/tree/main"
GITHUB_EDIT = GITHUB_REPO + "/edit/main"
CODESPACES_URL = "https://codespaces.new/amir-ghz/Auto-EDA?quickstart=1"
SITE_URL = "https://amir-ghz.github.io/Auto-EDA/"
DEFAULT_DESC = ("Auto-EDA is an agentic, fully open-source RTL-to-GDS physical-design workflow. "
                "An AI coding agent takes synthesizable Verilog to a DRC-clean GDSII layout with Yosys, "
                "OpenROAD and KLayout.")

# ---------------------------------------------------------------------------------------------
# Page registry (reading order)
# ---------------------------------------------------------------------------------------------

# (number, source markdown, output html, plain title, one-line description)
LEARN_PAGES: List[Tuple[str, str, str, str, str]] = [
    ("00", "docs/00_PHILOSOPHY.md", "manual/00-philosophy.html", "Philosophy and review gates",
     "Why a human states intent, an agent runs the loop, and five gates sit in between."),
    ("01", "docs/01_TOOLCHAIN.md", "manual/01-toolchain.html", "Free toolchain and container",
     "The free tools, the one container that pins their versions, and the single patch this repo carries."),
    ("02", "docs/02_FLOW.md", "manual/02-flow.html", "The five-stage flow",
     "From verified code to a routed layout: what each stage does and where it stops for review."),
    ("03", "docs/03_HARD_RULES.md", "manual/03-hard-rules.html", "Hard rules (the fix map)",
     "Thirteen traps that cost days, plus a symptom-to-fix table for the errors you will meet."),
    ("04", "docs/04_PARALLELISM.md", "manual/04-parallelism.html", "Running trials in parallel",
     "Use a many-core machine well: harden blocks at once and launch brackets instead of serial retries."),
    ("05", "docs/05_AREA_METHODOLOGY.md", "manual/05-area-methodology.html", "Measuring area honestly",
     "Report what you measured at the node you measured it; scale separately and label it."),
    ("06", "docs/06_FIGURES.md", "manual/06-figures.html", "Die figures from real layouts",
     "How the die picture is drawn from the routed layout, and what its caption must disclose."),
    ("07", "docs/07_WORKED_EXAMPLE.md", "manual/07-worked-example.html", "Worked example, end to end",
     "A full run, step by step: what the human asks, what the agent does, where it stops."),
    ("09", "docs/09_HOW_IT_WORKS.md", "manual/09-how-it-works.html", "How it works",
     "The framework's architecture, the agent roster, the skills, and the operating loop."),
]
RELATED_WORK = ("docs/08_RELATED_WORK.md", "manual/08-related-work.html", "Related work and citations",
                "Where Auto-EDA sits among published flows and agents, with full references.")

SKILL_ORDER = [
    "sram-planner", "rtl-verify", "block-harden", "chip-assemble",
    "congestion-doctor", "timing-doctor", "area-audit", "pnr-sweep",
    "die-figure", "node-port", "postmortem-distill",
]
AGENT_ORDER = [
    "eda-orchestrator", "rtl-designer", "pnr-engineer", "congestion-doctor",
    "area-analyst", "baseline-researcher", "figure-artist",
]

GROUP_START = "Start here"
GROUP_EXAMPLES = "Examples"
GROUP_LEARN = "Learn the flow"
GROUP_REF = "Reference"


def src_exists(rel: str) -> bool:
    return os.path.isfile(os.path.join(REPO_ROOT, rel))


def read_src(rel: str) -> str:
    with open(os.path.join(REPO_ROOT, rel), "r", encoding="utf-8") as f:
        return f.read()


def build_registry() -> List[Dict[str, Any]]:
    """Return every navigable page, in reading order. Missing optional sources are skipped."""
    pages: List[Dict[str, Any]] = [
        dict(out="index.html", label="Overview", group=GROUP_START, src="README.md",
             desc="What Auto-EDA is, why it exists, how the flow works, and the MIT Eyeriss case study."),
    ]
    if src_exists("docs/PRIMER.md"):
        pages.append(dict(out="start/primer.html", label="New to chip design?", group=GROUP_START,
                          src="docs/PRIMER.md",
                          desc="Chip design in five minutes: the steps and words used everywhere else on this site."))
    pages.append(dict(out="start/quickstart.html", label="Quickstart", group=GROUP_START, src=None,
                      desc="Look, try, or run it on your own design: pick the path that fits."))
    if src_exists("docs/GLOSSARY.md"):
        pages.append(dict(out="start/glossary.html", label="Glossary", group=GROUP_START,
                          src="docs/GLOSSARY.md",
                          desc="Every abbreviation on this site, explained in one or two sentences."))
    pages += [
        dict(out="benchmarks/tiny-systolic-npu.html", label="Starter NPU", group=GROUP_EXAMPLES,
             src="examples/tiny_systolic_npu/README.md",
             desc="A small four-tile accelerator that goes through the whole flow in a few minutes."),
        dict(out="benchmarks/eyeriss-168pe.html", label="MIT Eyeriss replication", group=GROUP_EXAMPLES,
             src="examples/eyeriss_168pe/README.md",
             desc="195 hard blocks routed to zero violations and compared line by line with the published chip."),
        dict(out="viewer/index.html", label="Interactive chip viewer", group=GROUP_EXAMPLES, src=None,
             desc="Zoom into the real routed layouts, layer by layer, in your browser.", external=True),
    ]
    for num, src, out, title, desc in LEARN_PAGES:
        if src_exists(src):
            pages.append(dict(out=out, label=title, num=num, group=GROUP_LEARN, src=src, desc=desc))
    pages += [
        dict(out="reference/skills.html", label="Skills", group=GROUP_REF, src="skills",
             desc="The eleven written procedures the agent follows, one per task."),
        dict(out="reference/agents.html", label="Agents", group=GROUP_REF, src="agents",
             desc="The seven specialist roles and what each one is allowed to do."),
        dict(out="reference/tools-and-mcp.html", label="Tools, MCP and GitHub Action", group=GROUP_REF,
             src="AGENTS.md", desc="Command-line helpers, the MCP server, and the die-shot GitHub Action."),
        dict(out=RELATED_WORK[1], label=RELATED_WORK[2], group=GROUP_REF, src=RELATED_WORK[0],
             desc=RELATED_WORK[3]),
    ]
    return pages


def page_title(p: Dict[str, Any]) -> str:
    return f"{p['num']} · {p['label']}" if p.get("num") else p["label"]


# Map repo-relative source paths (and "@" shortcuts) to site-relative targets.
ROUTE_MAP: Dict[str, str] = {
    "README.md": "index.html",
    "@home": "index.html",
    "@viewer": "viewer/index.html",
    "@quickstart": "start/quickstart.html",
    "@primer": "start/primer.html",
    "@glossary": "start/glossary.html",
    "docs/PRIMER.md": "start/primer.html",
    "docs/GLOSSARY.md": "start/glossary.html",
    "examples/eyeriss_168pe": "benchmarks/eyeriss-168pe.html",
    "examples/eyeriss_168pe/README.md": "benchmarks/eyeriss-168pe.html",
    "examples/eyeriss_168pe/ITERATION_LOG.md": "benchmarks/eyeriss-168pe.html#autonomous-convergence-log",
    "examples/eyeriss_168pe/SIGNOFF_CERTIFICATE.md": "benchmarks/eyeriss-168pe.html#signoff-certificate",
    "examples/tiny_systolic_npu": "benchmarks/tiny-systolic-npu.html",
    "examples/tiny_systolic_npu/README.md": "benchmarks/tiny-systolic-npu.html",
    "AGENTS.md": "reference/tools-and-mcp.html",
    "action.yml": "reference/tools-and-mcp.html#github-action-die-shot",
    "skills": "reference/skills.html",
    "agents": "reference/agents.html",
    "scripts": "reference/tools-and-mcp.html",
    RELATED_WORK[0]: RELATED_WORK[1],
}
for _num, _src, _dst, _t, _d in LEARN_PAGES:
    ROUTE_MAP[_src] = _dst
for _sk in SKILL_ORDER:
    ROUTE_MAP[f"skills/{_sk}"] = f"reference/skills.html#skill-{_sk}"
    ROUTE_MAP[f"skills/{_sk}/SKILL.md"] = f"reference/skills.html#skill-{_sk}"
for _ag in AGENT_ORDER:
    ROUTE_MAP[f"agents/{_ag}.md"] = f"reference/agents.html#agent-{_ag}"

# Filled at build time: site-relative outputs that actually exist (used to drop dead "@" links).
BUILT_PAGES: set = set()


# ---------------------------------------------------------------------------------------------
# Markdown → HTML
# ---------------------------------------------------------------------------------------------

def slugify(text: str) -> str:
    clean = re.sub(r"`([^`]*)`", r"\1", text)
    clean = re.sub(r"[^\w\s\-]", "", clean).strip().lower()
    return re.sub(r"[\s_]+", "-", clean) or "sec"


def strip_frontmatter(md: str) -> Tuple[Dict[str, str], str]:
    meta: Dict[str, str] = {}
    if md.startswith("---\n"):
        end = md.find("\n---\n", 4)
        if end != -1:
            for line in md[4:end].splitlines():
                if ":" in line and not line.startswith(" "):
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip().lstrip(">").strip()
            return meta, md[end + 5:].lstrip("\n")
    return meta, md


def rel_from(page_out_rel: str, target: str) -> str:
    return os.path.relpath(target, os.path.dirname(page_out_rel) or ".").replace("\\", "/")


def resolve_link(href: str, src_rel_dir: str, page_out_rel: str) -> str:
    if href.startswith(("http://", "https://", "mailto:", "#")):
        return href
    anchor = ""
    path_part = href
    if "#" in href:
        path_part, anchor = href.split("#", 1)
        anchor = "#" + anchor
    if path_part.startswith("@"):
        norm = path_part
    else:
        norm = os.path.normpath(os.path.join(src_rel_dir, path_part)).replace("\\", "/")
        norm = re.sub(r"^(?:\./)+", "", norm).rstrip("/")
        if norm == ".":
            norm = ""
    if norm == "README.md" and ("quickstart" in anchor.lower() or "start-here" in anchor.lower()):
        norm, anchor = "@quickstart", ""
    elif norm == "README.md" and anchor:
        return f"{GITHUB_BLOB}/README.md{anchor}"
    if norm in ROUTE_MAP:
        target = ROUTE_MAP[norm]
        t_path, t_anc = (target.split("#", 1) + [""])[:2]
        if BUILT_PAGES and t_path not in BUILT_PAGES and t_path != "viewer/index.html":
            # Optional page not built (e.g. PRIMER.md missing): fall back to GitHub source.
            if not norm.startswith("@") and os.path.exists(os.path.join(REPO_ROOT, norm)):
                return f"{GITHUB_BLOB}/{norm}{anchor}"
            t_path, t_anc, anchor = "start/quickstart.html", "", ""
        final_anc = anchor or (f"#{t_anc}" if t_anc else "")
        return rel_from(page_out_rel, t_path) + final_anc
    if norm.startswith("docs/assets/") and not norm.startswith("docs/assets/site/"):
        return rel_from(page_out_rel, "assets/images/" + os.path.basename(norm))
    full_fs = os.path.join(REPO_ROOT, norm)
    if norm and os.path.isdir(full_fs):
        return f"{GITHUB_TREE}/{norm}{anchor}"
    if norm and os.path.isfile(full_fs):
        return f"{GITHUB_BLOB}/{norm}{anchor}"
    return href


def convert_math_inline(s: str) -> str:
    s = s.replace(r"$(65/45)^2 = 2.0864\times$", "(65/45)<sup>2</sup> = 2.0864&times;")
    s = s.replace(r"$(65/45)^2$", "(65/45)<sup>2</sup>")
    s = s.replace(r"\times (65/45)^2", "&times; (65/45)<sup>2</sup>")
    s = s.replace(r"$f_{\max} = 515.2\text{ MHz}$", "<i>f</i><sub>max</sub> = 515.2 MHz")
    s = s.replace(r"$f_{\max}$", "<i>f</i><sub>max</sub>")
    s = re.sub(r"\$\\times\$", "&times;", s)
    return re.sub(r"\$([^$\s][^$]*)\$", lambda m: f"<code>{html.escape(m.group(1))}</code>", s)


ALLOWED_INLINE_TAGS = r"</?(?:sup|sub|i|b|kbd|br\s*/?)>|&times;"


def render_inline(text: str, src_rel_dir: str, page_out_rel: str) -> str:
    code_tokens: List[str] = []

    def save_code(m: re.Match) -> str:
        code_tokens.append(f"<code>{html.escape(m.group(1))}</code>")
        return f"\x00CODE{len(code_tokens) - 1}\x00"

    s = re.sub(r"`([^`]+)`", save_code, text)
    s = convert_math_inline(s)

    link_tokens: List[str] = []

    def save_img(m: re.Match) -> str:
        alt, url = m.group(1), m.group(2).strip()
        resolved = resolve_link(url, src_rel_dir, page_out_rel)
        link_tokens.append(f'<img src="{html.escape(resolved)}" alt="{html.escape(alt)}" loading="lazy">')
        return f"\x00LINK{len(link_tokens) - 1}\x00"

    s = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)", save_img, s)

    def save_link(m: re.Match) -> str:
        lbl_raw, url_raw = m.group(1), m.group(2).strip()
        resolved = resolve_link(url_raw, src_rel_dir, page_out_rel)
        lbl_html = render_inline(lbl_raw, src_rel_dir, page_out_rel)
        ext = ' target="_blank" rel="noopener"' if resolved.startswith("http") else ""
        link_tokens.append(f'<a href="{html.escape(resolved)}"{ext}>{lbl_html}</a>')
        return f"\x00LINK{len(link_tokens) - 1}\x00"

    s = re.sub(r"\[((?:[^\[\]]|\x00)+)\]\(([^)\s]+)\)", save_link, s)

    placeholders: List[str] = []

    def save_tag(m: re.Match) -> str:
        placeholders.append(m.group(0))
        return f"\x00TAG{len(placeholders) - 1}\x00"

    s = re.sub(ALLOWED_INLINE_TAGS, save_tag, s)
    s = html.escape(s, quote=False)
    for i, t in enumerate(placeholders):
        s = s.replace(f"\x00TAG{i}\x00", t)

    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\*\w])\*([^*\s][^*]*)\*(?![\*\w])", r"<em>\1</em>", s)
    s = re.sub(r"(?<![\w])_([^_\s][^_]*)_(?![\w])", r"<em>\1</em>", s)

    for _ in range(2):  # links may contain code tokens and vice versa
        for i, tok in enumerate(link_tokens):
            s = s.replace(f"\x00LINK{i}\x00", tok)
        for i, tok in enumerate(code_tokens):
            s = s.replace(f"\x00CODE{i}\x00", tok)
    return s


SUMMARY_LABELS = ("in plain terms", "read this if")
ALERT_LABELS = {"NOTE": "Note", "TIP": "Tip", "IMPORTANT": "Important", "WARNING": "Warning", "CAUTION": "Caution"}
LABEL_RE = re.compile(r"^\*\*([^*]{2,40}?)\s*[:.]\s*\*\*\s*(.*)$")


def render_code_block(code: str, lang: str) -> str:
    lang_lbl = "" if lang in ("", "text", "txt", "plain") else lang
    return (
        '<div class="code-wrap">'
        f'<div class="code-hdr"><span class="code-lang">{html.escape(lang_lbl)}</span>'
        '<button class="copy-btn" type="button" aria-label="Copy code">Copy</button></div>'
        f'<pre><code class="lang-{html.escape(lang or "text")}">{html.escape(code)}</code></pre></div>'
    )


def render_summary(rows: List[Tuple[str, str]]) -> str:
    out = ['<aside class="summary" aria-label="Summary">']
    for label, body in rows:
        out.append(
            f'<div class="summary-row"><div class="summary-k">{html.escape(label)}</div>'
            f'<div class="summary-v">{body}</div></div>'
        )
    out.append("</aside><!--/summary-->")
    return "".join(out)


def render_markdown(
    md_raw: str,
    src_rel_dir: str,
    page_out_rel: str,
    id_prefix: str = "",
) -> Tuple[str, List[Tuple[int, str, str]]]:
    """Compile GitHub-flavoured Markdown into HTML plus a (level, id, title) table of contents."""
    _, md = strip_frontmatter(md_raw)
    lines = md.splitlines()
    out: List[str] = []
    toc: List[Tuple[int, str, str]] = []
    used_ids: Dict[str, int] = {}
    summary_rows: Optional[List[Tuple[str, str]]] = None  # rows of the summary at out[-1]
    i = 0
    n = len(lines)

    def inl(t: str) -> str:
        return render_inline(t, src_rel_dir, page_out_rel)

    def push(chunk: str, rows: Optional[List[Tuple[str, str]]] = None) -> None:
        nonlocal summary_rows
        if rows is not None and summary_rows is not None and out and out[-1].startswith('<aside class="summary"'):
            summary_rows = summary_rows + rows
            out[-1] = render_summary(summary_rows)
            return
        out.append(chunk if rows is None else render_summary(rows))
        summary_rows = rows

    def labelled_rows(paras: List[str]) -> Optional[List[Tuple[str, str]]]:
        if not paras:
            return None
        m0 = LABEL_RE.match(paras[0])
        if not m0 or m0.group(1).strip().lower() not in SUMMARY_LABELS:
            return None
        rows: List[Tuple[str, str]] = []
        for p in paras:
            m = LABEL_RE.match(p)
            if m:
                lbl = m.group(1).strip()
                rows.append((lbl[0].upper() + lbl[1:], f"<p>{inl(m.group(2))}</p>"))
            elif rows:
                rows[-1] = (rows[-1][0], rows[-1][1] + f"<p>{inl(p)}</p>")
        return rows

    while i < n:
        line = lines[i]
        stripped = line.strip()

        # Raw centred-image HTML block (<p align="center"> + <img>)
        if stripped.startswith("<p") and ((i + 1 < n and "<img " in lines[i + 1]) or "<img " in stripped):
            block = [line]
            if "</p>" not in stripped:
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
            raw_html = re.sub(r'\s(?:width|height)="\d+"', "", raw_html)
            raw_html = re.sub(r"<p[^>]*>", "", raw_html).replace("</p>", "")
            push(f'<figure class="doc-figure chip-frame">{raw_html.strip()}</figure>')
            continue

        # Raw HTML passthrough for a few block tags authors commonly use
        if re.match(r"^</?(details|summary|div|br|picture|source)\b", stripped):
            raw = re.sub(
                r'(src|srcset)="([^"]+)"',
                lambda m: f'{m.group(1)}="{html.escape(resolve_link(m.group(2), src_rel_dir, page_out_rel))}"',
                stripped,
            )
            m_sum = re.match(r"^<summary>(.*)</summary>$", raw)
            push(f"<summary>{inl(m_sum.group(1))}</summary>" if m_sum else raw)
            i += 1
            continue

        if not stripped:
            i += 1
            continue

        if re.match(r"^(-{3,}|\*{3,}|_{3,})\s*$", stripped):
            push('<hr class="doc-hr">')
            i += 1
            continue

        m_fence = re.match(r"^(`{3,}|~{3,})\s*([\w+\-.]*)", stripped)
        if m_fence:
            fence = m_fence.group(1)
            lang = m_fence.group(2) or "text"
            indent = len(line) - len(line.lstrip())
            code_lines: List[str] = []
            i += 1
            while i < n and not lines[i].strip().startswith(fence):
                code_lines.append(lines[i][indent:] if lines[i][:indent].strip() == "" else lines[i])
                i += 1
            i += 1
            push(render_code_block("\n".join(code_lines), lang))
            continue

        m_hdr = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", stripped)
        if m_hdr:
            lvl = len(m_hdr.group(1))
            raw_title = m_hdr.group(2).strip()
            base_id = (id_prefix + slugify(raw_title)).strip("-")
            cnt = used_ids.get(base_id, 0)
            used_ids[base_id] = cnt + 1
            hid = base_id if cnt == 0 else f"{base_id}-{cnt}"
            plain_title = md_to_plain(raw_title)
            if lvl in (2, 3):
                toc.append((lvl, hid, plain_title))
            push(
                f'<h{lvl} id="{hid}">{inl(raw_title)}'
                f'<a class="hdr-anchor" href="#{hid}" aria-label="Link to this section">#</a></h{lvl}>'
            )
            i += 1
            continue

        if "|" in stripped and i + 1 < n and re.match(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$", lines[i + 1]):
            def split_row(row: str) -> List[str]:
                row = row.strip()
                if row.startswith("|"):
                    row = row[1:]
                if row.endswith("|"):
                    row = row[:-1]
                cells, buf, in_code = [], "", False
                for ch in row:
                    if ch == "`":
                        in_code = not in_code
                    if ch == "|" and not in_code:
                        cells.append(buf.strip())
                        buf = ""
                    else:
                        buf += ch
                cells.append(buf.strip())
                return cells

            hdr_cells = split_row(stripped)
            aligns: List[str] = []
            for sc in split_row(lines[i + 1]):
                if sc.startswith(":") and sc.endswith(":"):
                    aligns.append(' class="al-c"')
                elif sc.endswith(":"):
                    aligns.append(' class="al-r"')
                else:
                    aligns.append("")
            i += 2
            rows_html: List[str] = []
            while i < n and "|" in lines[i] and lines[i].strip():
                tds = []
                for ci, cell in enumerate(split_row(lines[i])):
                    al = aligns[ci] if ci < len(aligns) else ""
                    tds.append(f"<td{al}>{inl(cell)}</td>")
                rows_html.append("<tr>" + "".join(tds) + "</tr>")
                i += 1
            ths = []
            for ci, cell in enumerate(hdr_cells):
                al = aligns[ci] if ci < len(aligns) else ""
                ths.append(f'<th scope="col"{al}>{inl(cell)}</th>')
            push(
                '<div class="table-scroll" tabindex="0"><table class="doc-table">'
                f'<thead><tr>{"".join(ths)}</tr></thead>'
                f'<tbody>{"".join(rows_html)}</tbody></table></div>'
            )
            continue

        if stripped.startswith(">"):
            q_lines: List[str] = []
            while i < n and lines[i].strip().startswith(">"):
                q_lines.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            paras: List[str] = []
            cur: List[str] = []
            for ql in q_lines:
                s = ql.strip()
                if not s:
                    if cur:
                        paras.append(" ".join(cur))
                        cur = []
                    continue
                if cur and (LABEL_RE.match(s) or re.match(r"^[-*]\s+", s)):
                    paras.append(" ".join(cur))
                    cur = []
                cur.append(s)
            if cur:
                paras.append(" ".join(cur))
            rows = labelled_rows(paras)
            if rows:
                push("", rows)
                continue
            m_alert = re.match(r"^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*(.*)$", paras[0]) if paras else None
            if m_alert:
                kind = m_alert.group(1)
                first = m_alert.group(2)
                body_paras = ([first] if first else []) + paras[1:]
                inner = "".join(f"<p>{inl(p)}</p>" for p in body_paras)
                push(f'<div class="callout callout-{kind.lower()}"><p class="callout-k">{ALERT_LABELS[kind]}</p>{inner}</div>')
                continue
            inner = "".join(f"<p>{inl(p)}</p>" for p in paras)
            push(f'<blockquote class="callout">{inner}</blockquote>')
            continue

        m_ul = re.match(r"^(\s*)([-*+])\s+(.+)$", line)
        m_ol = re.match(r"^(\s*)(\d+)[.)]\s+(.+)$", line)
        if m_ul or m_ol:
            tag = "ol" if m_ol else "ul"
            start_attr = ""
            if m_ol and m_ol.group(2) != "1":
                start_attr = f' start="{int(m_ol.group(2))}"'
            items: List[str] = []
            while i < n:
                cur_line = lines[i]
                m_item = re.match(r"^(\s*)(?:\d+[.)]|[-*+])\s+(.+)$", cur_line)
                if not (m_item and len(m_item.group(1)) <= 1):
                    break
                item_chunks = [m_item.group(2).strip()]
                i += 1
                while i < n:
                    nxt = lines[i]
                    if not nxt.strip():
                        if i + 1 < n and lines[i + 1].startswith("  ") and lines[i + 1].strip():
                            i += 1
                            continue
                        break
                    if re.match(r"^(?:\d+[.)]|[-*+])\s+", nxt.lstrip()) and len(nxt) - len(nxt.lstrip()) <= 1:
                        break
                    if nxt.startswith("  ") or nxt.startswith("\t"):
                        sub_s = nxt.strip()
                        if sub_s.startswith("```"):
                            sub_lang = sub_s[3:].strip() or "text"
                            ind = len(nxt) - len(nxt.lstrip())
                            sub_code: List[str] = []
                            i += 1
                            while i < n and not lines[i].strip().startswith("```"):
                                sub_code.append(lines[i][ind:] if lines[i][:ind].strip() == "" else lines[i])
                                i += 1
                            i += 1
                            item_chunks.append("\x01" + render_code_block("\n".join(sub_code), sub_lang))
                        elif re.match(r"^(?:[-*+]|\d+[.)])\s+", sub_s):
                            sub_tag = "ol" if re.match(r"^\d", sub_s) else "ul"
                            sub_items: List[str] = []
                            while i < n and lines[i].strip() and (lines[i].startswith("  ") or lines[i].startswith("\t")):
                                sm = re.match(r"^\s*(?:[-*+]|\d+[.)])\s+(.+)$", lines[i])
                                if sm:
                                    sub_items.append(sm.group(1).strip())
                                elif sub_items:
                                    sub_items[-1] += " " + lines[i].strip()
                                i += 1
                            sub_html = "".join(f"<li>{inl(si)}</li>" for si in sub_items)
                            item_chunks.append(f"\x01<{sub_tag}>{sub_html}</{sub_tag}>")
                        else:
                            item_chunks.append(sub_s)
                            i += 1
                    else:
                        if re.match(r"^(#{1,6}\s|```|>|\|)", nxt.strip()):
                            break
                        item_chunks.append(nxt.strip())
                        i += 1
                parts: List[str] = []
                text_buf: List[str] = []

                def flush_text() -> None:
                    if not text_buf:
                        return
                    txt = " ".join(text_buf)
                    chk = ""
                    m_chk = re.match(r"^(?:\*\*)?\[( |x|X)\](?:\*\*)?\s*(.*)$", txt)
                    if m_chk:
                        done = m_chk.group(1).lower() == "x"
                        chk = f'<span class="chk {"done" if done else "todo"}">{"Done" if done else "Planned"}</span> '
                        txt = m_chk.group(2)
                    parts.append(chk + inl(txt))
                    text_buf.clear()

                for ch in item_chunks:
                    if ch.startswith("\x01"):
                        flush_text()
                        parts.append(ch[1:])
                    else:
                        text_buf.append(ch)
                flush_text()
                items.append(f"<li>{''.join(parts)}</li>")
            push(f'<{tag} class="doc-list"{start_attr}>{"".join(items)}</{tag}>')
            continue

        para: List[str] = []
        while i < n and lines[i].strip() and not re.match(
            r"^(#{1,6}\s|```|~~~|>|(-{3,}|\*{3,})\s*$|\s*[-*+]\s|\s*\d+[.)]\s)", lines[i].strip()
        ):
            if "|" in lines[i] and i + 1 < n and re.match(r"^\s*\|?\s*:?-{2,}", lines[i + 1]):
                break
            para.append(lines[i].strip())
            i += 1
        if not para:
            para = [stripped]
            i += 1
        joined = " ".join(para)
        rows = labelled_rows([joined])
        if rows:
            push("", rows)
            continue
        if re.fullmatch(r"!\[[^\]]*\]\([^)]+\)", joined):
            push(f'<figure class="doc-figure chip-frame">{inl(joined)}</figure>')
            continue
        push(f"<p>{inl(joined)}</p>")

    return "\n".join(out), toc


# ---------------------------------------------------------------------------------------------
# Glossary
# ---------------------------------------------------------------------------------------------

def md_to_plain(s: str) -> str:
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"`([^`]*)`", r"\1", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    s = re.sub(r"(?<![\w*])\*([^*\s][^*]*)\*(?![\w*])", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def toc_label(title: str) -> str:
    """Shorten long headings for the 'On this page' lists (keep the part before an em dash)."""
    t = title
    if len(t) > 48 and " — " in t:
        t = t.split(" — ", 1)[0]
    return t if len(t) <= 72 else t[:69].rstrip() + "…"


def first_sentence(s: str) -> str:
    plain = md_to_plain(s)
    m = re.search(r"^(.+?[.!?])(?:\s+(?=[A-Z(\"'])|$)", plain)
    out = m.group(1) if m else plain
    return out if len(out) <= 240 else out[:237].rstrip() + "…"


def parse_glossary(md: str) -> Tuple[str, List[Dict[str, Any]]]:
    """Parse docs/GLOSSARY.md: '## Group', then '### ABBR — Full Name' or '### Term' + definition."""
    _, body = strip_frontmatter(md)
    lines = body.splitlines()
    intro: List[str] = []
    groups: List[Dict[str, Any]] = []
    cur_group: Optional[Dict[str, Any]] = None
    cur_entry: Optional[Dict[str, Any]] = None
    used: Dict[str, int] = {}
    for line in lines:
        st = line.strip()
        if st.startswith("# ") and not groups:
            continue
        m2 = re.match(r"^##\s+(.+)$", st)
        m3 = re.match(r"^###\s+(.+)$", st)
        if m2 and not st.startswith("###"):
            cur_group = dict(title=m2.group(1).strip(), id="group-" + slugify(m2.group(1)), entries=[])
            groups.append(cur_group)
            cur_entry = None
            continue
        if m3:
            if cur_group is None:
                cur_group = dict(title="Terms", id="group-terms", entries=[])
                groups.append(cur_group)
            head = m3.group(1).strip()
            mm = re.match(r"^(.+?)\s+[—–]\s+(.+)$", head)
            term, full = (mm.group(1).strip(), mm.group(2).strip()) if mm else (head, "")
            term_plain = md_to_plain(term)
            base = "term-" + slugify(term_plain)
            k = used.get(base, 0)
            used[base] = k + 1
            cur_entry = dict(term=term_plain, full=md_to_plain(full), id=base if k == 0 else f"{base}-{k}", lines=[])
            cur_group["entries"].append(cur_entry)
            continue
        if cur_entry is not None:
            cur_entry["lines"].append(line)
        elif cur_group is None:
            intro.append(line)
    for g in groups:
        for e in g["entries"]:
            e["def_md"] = "\n".join(e.pop("lines")).strip()
            e["first"] = first_sentence(e["def_md"].split("\n\n")[0]) if e["def_md"] else ""
    return "\n".join(intro).strip(), groups


def glossary_index(groups: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Entries eligible for automatic <abbr> wrapping: 'ABBR — Full' entries and all-caps terms."""
    out: List[Dict[str, Any]] = []
    for g in groups:
        for e in g["entries"]:
            term = e["term"]
            is_caps = bool(re.fullmatch(r"[A-Z][A-Z0-9&/\-]*[A-Z0-9]", term))
            if not (e["full"] or is_caps) or len(term) < 2:
                continue
            keys = [term]
            m_alias = re.match(r"^(.+?)\s*\((.+)\)$", term)
            if m_alias:
                keys = [m_alias.group(1).strip()] + [a.strip() for a in re.split(r"[,/]", m_alias.group(2))]
            title = f"{e['full']} — {e['first']}" if e["full"] else f"{term} — {e['first']}"
            for key in keys:
                esc = html.escape(key, quote=False)
                out.append(dict(
                    key=key, id=e["id"], title=title.strip(" —"),
                    rx=re.compile(r"(?<![A-Za-z0-9_\-/.])" + re.escape(esc) + r"(?![A-Za-z0-9_/]|-[A-Za-z0-9])"),
                ))
    out.sort(key=lambda d: -len(d["key"]))
    return out


GLOSS_SKIP_TAGS = {"a", "code", "pre", "h1", "h2", "h3", "h4", "h5", "h6", "th", "abbr", "button",
                   "script", "style", "kbd", "summary", "figcaption", "nav", "label", "select", "option"}


def apply_glossary(body_html: str, entries: List[Dict[str, Any]], page_out_rel: str) -> str:
    """Wrap the first occurrence of each glossary abbreviation in body text with an <abbr> link."""
    if not entries:
        return body_html
    gloss_href = rel_from(page_out_rel, "start/glossary.html")
    parts = re.split(r"(<[^>]+>)", body_html)
    depth = 0
    used_ids: set = set()
    for idx, part in enumerate(parts):
        if part.startswith("<"):
            m = re.match(r"<(/?)([a-zA-Z0-9]+)", part)
            if m and m.group(2).lower() in GLOSS_SKIP_TAGS:
                if m.group(1):
                    depth = max(0, depth - 1)
                elif not part.endswith("/>"):
                    depth += 1
            continue
        if depth or not part.strip():
            continue
        spans: List[Tuple[int, int, Dict[str, Any]]] = []
        for e in entries:
            if e["id"] in used_ids:
                continue
            mt = e["rx"].search(part)
            if not mt:
                continue
            a, b = mt.span()
            if any(not (b <= s0 or a >= s1) for s0, s1, _ in spans):
                continue
            spans.append((a, b, e))
            used_ids.add(e["id"])
        if not spans:
            continue
        spans.sort(key=lambda t: t[0])
        buf, pos = [], 0
        for a, b, e in spans:
            buf.append(part[pos:a])
            buf.append(
                f'<a class="gloss" href="{gloss_href}#{e["id"]}">'
                f'<abbr title="{html.escape(e["title"])}">{part[a:b]}</abbr></a>'
            )
            pos = b
        buf.append(part[pos:])
        parts[idx] = "".join(buf)
    return "".join(parts)


def build_glossary_page(md: str, page_out: str) -> Tuple[str, List[Tuple[int, str, str]], List[Dict[str, Any]]]:
    intro_md, groups = parse_glossary(md)
    h1_m = re.search(r"(?m)^#\s+(.+)$", md)
    title = h1_m.group(1).strip() if h1_m else "Glossary"
    intro_html, _ = render_markdown(intro_md, "docs", page_out) if intro_md else ("", [])
    all_entries = [e for g in groups for e in g["entries"]]
    by_letter: Dict[str, List[Dict[str, Any]]] = {}
    for e in sorted(all_entries, key=lambda x: x["term"].lower()):
        ch = e["term"][0].upper()
        by_letter.setdefault(ch if ch.isalpha() else "#", []).append(e)
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    bar = []
    for L in letters + ("#" if "#" in by_letter else ""):
        if L in by_letter:
            bar.append(f'<a href="#az-{L if L != "#" else "num"}">{L}</a>')
        else:
            bar.append(f'<span aria-hidden="true">{L}</span>')
    az_cols = []
    for L, es in sorted(by_letter.items()):
        lid = L if L != "#" else "num"
        links = "".join(
            f'<li><a href="#{e["id"]}">{html.escape(e["term"])}</a>'
            + (f' <span class="az-full">{html.escape(e["full"])}</span>' if e["full"] else "")
            + "</li>"
            for e in es
        )
        az_cols.append(f'<div class="az-block"><p class="az-letter" id="az-{lid}">{L}</p><ul>{links}</ul></div>')
    group_chips = "".join(f'<a class="chip-link" href="#{g["id"]}">{html.escape(g["title"])}</a>' for g in groups)
    sections = []
    toc: List[Tuple[int, str, str]] = [(2, "a-z-index", "A–Z index")]
    for g in groups:
        toc.append((2, g["id"], g["title"]))
        items = []
        for e in g["entries"]:
            def_html, _ = render_markdown(e["def_md"], "docs", page_out) if e["def_md"] else ("", [])
            full = f'<span class="gloss-full">{html.escape(e["full"])}</span>' if e["full"] else ""
            items.append(
                f'<div class="gloss-entry" id="{e["id"]}"><h3 class="gloss-term">'
                f'<span class="gloss-abbr">{html.escape(e["term"])}</span>{full}'
                f'<a class="hdr-anchor" href="#{e["id"]}" aria-label="Link to {html.escape(e["term"])}">#</a></h3>'
                f'<div class="gloss-def">{def_html}</div></div>'
            )
        sections.append(
            f'<h2 id="{g["id"]}">{html.escape(g["title"])}<a class="hdr-anchor" href="#{g["id"]}" aria-label="Link to this section">#</a></h2>'
            + "".join(items)
        )
    body = (
        f'<h1 id="glossary">{html.escape(title)}</h1>\n{intro_html}\n'
        f'<div class="gloss-groups" aria-label="Topics">{group_chips}</div>'
        f'<h2 id="a-z-index">A–Z index<a class="hdr-anchor" href="#a-z-index" aria-label="Link to this section">#</a></h2>'
        f'<nav class="az-bar" aria-label="Letters">{"".join(bar)}</nav>'
        f'<div class="az-grid">{"".join(az_cols)}</div>'
        + "".join(sections)
    )
    return body, toc, groups


# ---------------------------------------------------------------------------------------------
# Styles and scripts (embedded; no external assets)
# ---------------------------------------------------------------------------------------------

SITE_CSS = r"""
:root {
  --font-sans: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, "Noto Sans", sans-serif;
  --font-mono: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, "Liberation Mono", monospace;
  --header-h: 60px;
  --sidebar-w: 272px;
  --radius: 10px;

  /* Dark "silicon" theme is the default: near-black with gold (metal) and cyan (via) accents */
  --bg: #0b0d10;
  --bg-subtle: #101419;
  --bg-muted: #171c23;
  --border: #222932;
  --border-strong: #313a45;
  --text: #f2f4f7;
  --text-body: #c4cbd5;
  --text-muted: #8e98a5;
  --accent: #e8b53d;
  --accent-hover: #f3c862;
  --accent-soft: rgba(232, 181, 61, 0.09);
  --accent-border: rgba(232, 181, 61, 0.30);
  --on-accent: #16110a;
  --cyan: #5cc8d8;
  --cyan-soft: rgba(92, 200, 216, 0.10);
  --cyan-border: rgba(92, 200, 216, 0.32);
  --ok: #56c98f;
  --ok-soft: rgba(86, 201, 143, 0.12);
  --warn: #f0b75a;
  --warn-soft: rgba(240, 183, 90, 0.08);
  --code-bg: #12161c;
  --code-text: #e3e8ee;
  --chip-bg: #06080a;
  --chip-border: #262e38;
  --chip-text: #a3adba;
  --shadow-sm: 0 1px 0 rgba(255, 255, 255, 0.02) inset;
  --shadow-md: 0 12px 36px rgba(0, 0, 0, 0.45);
  --scrim: rgba(0, 0, 0, 0.6);
  color-scheme: dark;
}
html[data-theme="light"] {
  --bg: #ffffff;
  --bg-subtle: #f8f7f4;
  --bg-muted: #f0eee9;
  --border: #e7e3db;
  --border-strong: #d3cdc1;
  --text: #15130f;
  --text-body: #36322c;
  --text-muted: #686155;
  --accent: #8f5c00;
  --accent-hover: #6f4700;
  --accent-soft: #fbf4e4;
  --accent-border: #ebd6a8;
  --on-accent: #ffffff;
  --cyan: #0e7490;
  --cyan-soft: #e8f6f9;
  --cyan-border: #b5e1ea;
  --ok: #157347;
  --ok-soft: #e7f5ed;
  --warn: #8a5300;
  --warn-soft: #fff6e3;
  --code-bg: #f7f6f3;
  --code-text: #1f1c18;
  --chip-bg: #08090b;
  --chip-border: #1d2229;
  --chip-text: #a9b3c1;
  --shadow-sm: 0 1px 2px rgba(20, 16, 10, 0.05);
  --shadow-md: 0 2px 4px rgba(20, 16, 10, 0.04), 0 12px 32px rgba(20, 16, 10, 0.08);
  --scrim: rgba(20, 16, 10, 0.35);
  color-scheme: light;
}

*, *::before, *::after { box-sizing: border-box; }
* { margin: 0; padding: 0; }
html {
  background: var(--bg); color: var(--text-body);
  font-family: var(--font-sans); font-size: 16px; line-height: 1.6;
  -webkit-font-smoothing: antialiased; text-rendering: optimizeLegibility;
  scroll-padding-top: calc(var(--header-h) + 20px);
  -webkit-text-size-adjust: 100%;
}
@media (prefers-reduced-motion: no-preference) { html { scroll-behavior: smooth; } }
body { min-height: 100vh; display: flex; flex-direction: column; overflow-x: hidden; }
img { max-width: 100%; height: auto; }
a { color: var(--accent); text-decoration: none; }
a:hover { color: var(--accent-hover); text-decoration: underline; text-underline-offset: 3px; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; border-radius: 4px; }
::selection { background: var(--accent-border); }
.skip-link {
  position: absolute; left: 12px; top: -48px; z-index: 100; padding: 8px 14px;
  background: var(--accent); color: var(--on-accent); border-radius: 8px; font-weight: 600;
}
.skip-link:focus { top: 10px; text-decoration: none; color: var(--on-accent); }
.visually-hidden { position: absolute !important; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }

/* ---- Top bar ---- */
.topbar {
  position: sticky; top: 0; z-index: 50; height: var(--header-h);
  background: var(--bg);
  background: color-mix(in srgb, var(--bg) 92%, transparent);
  -webkit-backdrop-filter: saturate(1.4) blur(10px); backdrop-filter: saturate(1.4) blur(10px);
  border-bottom: 1px solid var(--border);
}
.topbar-inner {
  height: 100%; max-width: 1440px; margin: 0 auto; padding: 0 24px;
  display: flex; align-items: center; gap: 28px;
}
.brand { display: inline-flex; align-items: center; gap: 10px; color: var(--text); font-weight: 650; font-size: 1.0625rem; letter-spacing: -0.01em; white-space: nowrap; }
.brand:hover { color: var(--text); text-decoration: none; }
.brand svg { color: var(--accent); flex: none; }
.top-nav { display: flex; align-items: center; gap: 4px; }
.top-nav a {
  color: var(--text-muted); font-size: 0.9375rem; font-weight: 500;
  padding: 6px 10px; border-radius: 8px; white-space: nowrap;
}
.top-nav a:hover { color: var(--text); background: var(--bg-muted); text-decoration: none; }
.top-nav a.active { color: var(--text); }
.top-actions { margin-left: auto; display: flex; align-items: center; gap: 8px; }
.search-btn {
  display: inline-flex; align-items: center; gap: 8px; height: 36px; padding: 0 10px 0 12px; min-width: 220px;
  background: var(--bg-subtle); border: 1px solid var(--border); border-radius: 9px;
  color: var(--text-muted); font: inherit; font-size: 0.9rem; cursor: pointer;
}
.search-btn:hover { border-color: var(--border-strong); color: var(--text); }
.search-btn .search-label { flex: 1; text-align: left; }
kbd, .kbd {
  font-family: var(--font-mono); font-size: 0.75rem; line-height: 1; padding: 3px 6px;
  border: 1px solid var(--border); border-bottom-width: 2px; border-radius: 5px;
  background: var(--bg); color: var(--text-muted);
}
.icon-btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 6px;
  height: 36px; min-width: 36px; padding: 0 10px; border-radius: 9px;
  background: transparent; border: 1px solid transparent; color: var(--text-muted);
  font: inherit; font-size: 0.9rem; font-weight: 500; cursor: pointer;
}
.icon-btn:hover { background: var(--bg-muted); color: var(--text); text-decoration: none; }
.theme-btn .i-moon { display: none; }
html[data-theme="light"] .theme-btn .i-moon { display: block; }
html[data-theme="light"] .theme-btn .i-sun { display: none; }
.star-btn {
  display: inline-flex; align-items: center; gap: 7px; height: 36px; padding: 0 13px; border-radius: 9px;
  border: 1px solid var(--accent-border); background: var(--accent-soft); color: var(--accent);
  font-size: 0.9rem; font-weight: 600; white-space: nowrap;
}
.star-btn:hover { background: var(--accent); color: var(--on-accent); border-color: var(--accent); text-decoration: none; }
.star-btn svg { flex: none; }
.menu-btn { display: none; margin-left: -8px; }

/* ---- Docs layout ---- */
.layout {
  flex: 1; width: 100%; max-width: 1440px; margin: 0 auto;
  display: grid; grid-template-columns: var(--sidebar-w) minmax(0, 1fr);
}
.sidebar {
  position: sticky; top: var(--header-h); height: calc(100vh - var(--header-h)); overflow-y: auto;
  padding: 28px 16px 48px 24px; border-right: 1px solid var(--border);
  overscroll-behavior: contain;
}
.nav-group + .nav-group { margin-top: 26px; }
.nav-title {
  font-size: 0.75rem; font-weight: 650; letter-spacing: 0.06em; text-transform: uppercase;
  color: var(--text-muted); padding: 0 10px 8px;
}
.nav-list { list-style: none; }
.nav-link {
  display: flex; align-items: baseline; gap: 10px; padding: 6px 10px; border-radius: 8px;
  color: var(--text-body); font-size: 0.9375rem; line-height: 1.4;
}
.nav-link:hover { background: var(--bg-muted); color: var(--text); text-decoration: none; }
.nav-link.active { background: var(--accent-soft); color: var(--accent); font-weight: 600; }
.nav-num { font-variant-numeric: tabular-nums; font-size: 0.8125rem; color: var(--text-muted); min-width: 1.4em; }
.nav-link.active .nav-num { color: var(--accent); }
.nav-ext { margin-left: auto; color: var(--text-muted); font-size: 0.8rem; }

.main { display: grid; grid-template-columns: minmax(0, 1fr) 220px; gap: 56px; padding: 40px 48px 96px; min-width: 0; }
.main.no-toc { grid-template-columns: minmax(0, 1fr); }
.article { max-width: 780px; min-width: 0; font-size: 1.0625rem; line-height: 1.7; overflow-wrap: break-word; }

.crumbs { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; font-size: 0.875rem; color: var(--text-muted); margin-bottom: 14px; }
.crumbs a { color: var(--text-muted); }
.crumbs a:hover { color: var(--accent); }
.crumbs [aria-current] { color: var(--text-body); }

.article h1 {
  font-size: clamp(1.875rem, 1.4rem + 1.6vw, 2.375rem); line-height: 1.2; letter-spacing: -0.022em;
  font-weight: 700; color: var(--text); margin-bottom: 12px; text-wrap: balance;
}
.page-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 14px; font-size: 0.875rem; color: var(--text-muted); margin-bottom: 30px; }
.page-meta a { color: var(--text-muted); }
.page-meta a:hover { color: var(--accent); }
.page-meta .dot { opacity: 0.6; }
.article h2 {
  font-size: 1.5rem; line-height: 1.3; letter-spacing: -0.015em; font-weight: 650; color: var(--text);
  margin: 3rem 0 0.9rem; padding-top: 1.4rem; border-top: 1px solid var(--border);
}
.article h1 + h2, .article .page-meta + h2 { border-top: 0; padding-top: 0; margin-top: 1.5rem; }
.article h3 { font-size: 1.1875rem; line-height: 1.4; font-weight: 650; color: var(--text); margin: 2.1rem 0 0.6rem; letter-spacing: -0.01em; }
.article h4 { font-size: 1.0625rem; font-weight: 650; color: var(--text); margin: 1.6rem 0 0.4rem; }
.article h5, .article h6 { font-size: 1rem; font-weight: 650; color: var(--text); margin: 1.2rem 0 0.4rem; }
.hdr-anchor { margin-left: 8px; color: var(--text-muted); font-weight: 400; opacity: 0; text-decoration: none; }
h1:hover .hdr-anchor, h2:hover .hdr-anchor, h3:hover .hdr-anchor, h4:hover .hdr-anchor, .hdr-anchor:focus-visible { opacity: 1; }
.hdr-anchor:hover { text-decoration: none; color: var(--accent); }

.article p { margin: 0 0 1.1em; max-width: 72ch; }
.article strong { color: var(--text); font-weight: 650; }
.article em { font-style: italic; }
.doc-list { margin: 0 0 1.2em 1.4em; max-width: 72ch; }
.doc-list li { margin: 0.35em 0; padding-left: 0.2em; }
.doc-list li::marker { color: var(--text-muted); }
.doc-list ul, .doc-list ol { margin: 0.35em 0 0.35em 1.3em; }
.doc-hr { border: 0; border-top: 1px solid var(--border); margin: 2.5rem 0; }
.article details { margin: 1rem 0; border: 1px solid var(--border); border-radius: var(--radius); padding: 12px 16px; }
.article summary { cursor: pointer; font-weight: 600; color: var(--text); }

code {
  font-family: var(--font-mono); font-size: 0.86em; background: var(--code-bg); color: var(--code-text);
  border: 1px solid var(--border); padding: 0.1em 0.38em; border-radius: 5px; overflow-wrap: anywhere;
}
a code { color: inherit; }
.code-wrap { position: relative; margin: 1.1rem 0 1.5rem; border: 1px solid var(--border); background: var(--code-bg); border-radius: var(--radius); overflow: hidden; }
.code-hdr { display: flex; align-items: center; justify-content: space-between; min-height: 34px; padding: 4px 8px 4px 14px; border-bottom: 1px solid var(--border); }
.code-lang { font-size: 0.75rem; font-weight: 600; color: var(--text-muted); letter-spacing: 0.03em; }
.copy-btn {
  font: inherit; font-size: 0.75rem; font-weight: 600; color: var(--text-muted); cursor: pointer;
  background: var(--bg); border: 1px solid var(--border); border-radius: 6px; padding: 3px 9px;
}
.copy-btn:hover { color: var(--text); border-color: var(--border-strong); }
pre { padding: 14px 16px; overflow-x: auto; font-family: var(--font-mono); font-size: 0.875rem; line-height: 1.6; tab-size: 4; }
pre code { background: none; border: 0; padding: 0; font-size: inherit; color: var(--code-text); overflow-wrap: normal; }

.table-scroll {
  overflow: auto; max-height: min(78vh, 920px); margin: 1.2rem 0 1.8rem;
  border: 1px solid var(--border); border-radius: var(--radius); background: var(--bg);
}
.doc-table { width: 100%; border-collapse: separate; border-spacing: 0; font-size: 0.9375rem; line-height: 1.55; font-variant-numeric: tabular-nums; }
.doc-table th {
  position: sticky; top: 0; z-index: 1; background: var(--bg-subtle); color: var(--text);
  font-weight: 650; font-size: 0.875rem; text-align: left; padding: 10px 14px;
  border-bottom: 1px solid var(--border); white-space: nowrap;
}
.doc-table td { padding: 10px 14px; border-bottom: 1px solid var(--border); vertical-align: top; min-width: 7rem; }
.doc-table tbody tr:nth-child(even) td { background: color-mix(in srgb, var(--bg-subtle) 60%, transparent); }
.doc-table tbody tr:last-child td { border-bottom: 0; }
.doc-table td:first-child { color: var(--text); }
.al-c { text-align: center !important; }
.al-r { text-align: right !important; }

.chk { display: inline-block; font-size: 0.75rem; font-weight: 650; padding: 1px 8px; border-radius: 999px; margin-right: 4px; vertical-align: 1px; }
.chk.done { background: var(--ok-soft); color: var(--ok); }
.chk.todo { background: var(--bg-muted); color: var(--text-muted); }

/* Callouts */
.summary {
  margin: 4px 0 2rem; padding: 18px 22px; border-radius: 12px;
  background: var(--accent-soft); border: 1px solid var(--accent-border);
}
.summary-row { display: grid; grid-template-columns: 9.5rem minmax(0, 1fr); gap: 4px 18px; }
.summary-row + .summary-row { margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--accent-border); }
.summary-k { font-size: 0.8125rem; font-weight: 700; color: var(--accent); padding-top: 3px; }
.summary-v p { margin: 0 0 0.5em; color: var(--text); }
.summary-v p:last-child { margin-bottom: 0; }
.callout {
  margin: 1.4rem 0; padding: 14px 18px; border-radius: var(--radius);
  background: var(--bg-subtle); border: 1px solid var(--border); border-left: 3px solid var(--border-strong);
  font-size: 0.96875rem;
}
.callout p { margin: 0 0 0.6em; }
.callout p:last-child { margin-bottom: 0; }
.callout-k { font-weight: 700; color: var(--text); font-size: 0.875rem; }
.callout-tip, .callout-note { border-left-color: var(--accent); }
.callout-warning, .callout-caution, .callout-important { border-left-color: var(--warn); background: var(--warn-soft); }

/* Chip imagery: always a dark frame */
.chip-frame { background: var(--chip-bg); border: 1px solid var(--chip-border); border-radius: 14px; padding: 12px; }
.chip-frame img { display: block; margin: 0 auto; border-radius: 6px; }
.chip-frame figcaption { color: var(--chip-text); font-size: 0.8125rem; line-height: 1.5; padding: 10px 4px 2px; }
.doc-figure { margin: 1.5rem 0 2rem; }

.cta-row { display: flex; flex-wrap: wrap; gap: 10px; margin: 0 0 1.8rem; }
.btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 8px;
  height: 44px; padding: 0 20px; border-radius: 10px; font-size: 0.9875rem; font-weight: 600;
  border: 1px solid transparent; white-space: nowrap; line-height: 1;
}
.btn:hover { text-decoration: none; }
.btn-primary { background: var(--accent); color: var(--on-accent); }
.btn-primary:hover { background: var(--accent-hover); color: var(--on-accent); }
.btn-secondary { background: var(--bg); color: var(--text); border-color: var(--border-strong); }
.btn-secondary:hover { background: var(--bg-subtle); color: var(--text); border-color: var(--text-muted); }
.btn.sm { height: 38px; padding: 0 14px; font-size: 0.9rem; }

.filter-bar { display: flex; align-items: center; gap: 12px; margin: 1rem 0 0.4rem; }
.filter-bar label { font-size: 0.875rem; font-weight: 600; color: var(--text); white-space: nowrap; }
.filter-bar input {
  flex: 1; min-width: 0; height: 40px; padding: 0 12px; border-radius: 9px; font: inherit; font-size: 0.9375rem;
  background: var(--bg); color: var(--text); border: 1px solid var(--border-strong);
}
.filter-bar input:focus { outline: 2px solid var(--accent); outline-offset: 1px; }
.filter-count { font-size: 0.8125rem; color: var(--text-muted); white-space: nowrap; }

/* Glossary */
a.gloss { color: inherit; text-decoration: none; }
a.gloss abbr { text-decoration: underline dotted; text-decoration-color: var(--text-muted); text-underline-offset: 3px; text-decoration-thickness: 1px; cursor: help; }
a.gloss:hover abbr { text-decoration-color: var(--accent); color: var(--accent); }
.gloss-tip {
  position: absolute; z-index: 90; max-width: 340px; padding: 10px 12px; border-radius: 9px;
  background: var(--text); color: var(--bg); font-size: 0.875rem; line-height: 1.5;
  box-shadow: var(--shadow-md); opacity: 0; pointer-events: none; transition: opacity 0.12s ease;
}
.gloss-tip.show { opacity: 1; }
.gloss-groups { display: flex; flex-wrap: wrap; gap: 8px; margin: 0.5rem 0 0.5rem; }
.chip-link {
  display: inline-block; padding: 5px 12px; border-radius: 999px; font-size: 0.875rem; font-weight: 500;
  border: 1px solid var(--border); color: var(--text-body); background: var(--bg);
}
.chip-link:hover { border-color: var(--accent-border); background: var(--accent-soft); color: var(--accent); text-decoration: none; }
.az-bar { display: flex; flex-wrap: wrap; gap: 2px; margin: 0.4rem 0 1.2rem; }
.az-bar a, .az-bar span { display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 30px; border-radius: 7px; font-size: 0.875rem; font-weight: 600; }
.az-bar a { color: var(--accent); }
.az-bar a:hover { background: var(--accent-soft); text-decoration: none; }
.az-bar span { color: var(--border-strong); }
.az-grid { columns: 3 210px; column-gap: 28px; margin-bottom: 1rem; font-size: 0.9375rem; }
.az-block { break-inside: avoid; margin-bottom: 14px; }
.az-letter { font-weight: 700; color: var(--text); margin: 0 0 2px !important; }
.az-block ul { list-style: none; }
.az-block li { line-height: 1.5; padding: 1px 0; }
.az-full { color: var(--text-muted); font-size: 0.8125rem; }
.gloss-entry { padding: 16px 0 6px; border-bottom: 1px solid var(--border); }
.gloss-entry:last-child { border-bottom: 0; }
.gloss-entry:target { background: var(--accent-soft); margin: 0 -14px; padding-left: 14px; padding-right: 14px; border-radius: 8px; }
.article .gloss-term { margin: 0 0 4px; display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 12px; font-size: 1.0625rem; }
.gloss-full { font-weight: 500; color: var(--text-muted); font-size: 0.96875rem; }
.gloss-def p { margin-bottom: 0.6em; }

/* Table of contents */
.toc { position: sticky; top: calc(var(--header-h) + 40px); align-self: start; max-height: calc(100vh - var(--header-h) - 64px); overflow-y: auto; font-size: 0.875rem; }
.toc-title { font-size: 0.75rem; font-weight: 650; letter-spacing: 0.06em; text-transform: uppercase; color: var(--text-muted); margin-bottom: 10px; }
.toc ul { list-style: none; border-left: 1px solid var(--border); }
.toc a { display: block; padding: 4px 0 4px 14px; margin-left: -1px; border-left: 2px solid transparent; color: var(--text-muted); line-height: 1.4; }
.toc a.lvl-3 { padding-left: 26px; font-size: 0.8125rem; }
.toc a:hover { color: var(--text); text-decoration: none; }
.toc a.active { color: var(--accent); border-left-color: var(--accent); }
.toc-inline { display: none; margin: 0 0 1.8rem; border: 1px solid var(--border); border-radius: var(--radius); padding: 10px 14px; font-size: 0.9375rem; }
.toc-inline summary { cursor: pointer; font-weight: 600; color: var(--text); }
.toc-inline ul { list-style: none; margin-top: 8px; }
.toc-inline li { padding: 3px 0; }
.toc-inline li.lvl-3 { padding-left: 16px; }

/* Next step */
.next-step { margin-top: 4rem; padding-top: 2rem; border-top: 1px solid var(--border); }
.next-card {
  display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 4px 20px;
  padding: 20px 22px; border: 1px solid var(--border); border-radius: 12px; background: var(--bg);
  box-shadow: var(--shadow-sm); color: var(--text-body);
}
.next-card:hover { border-color: var(--accent-border); background: var(--accent-soft); text-decoration: none; color: var(--text-body); }
.next-k { grid-column: 1; font-size: 0.8125rem; font-weight: 650; color: var(--accent); }
.next-title { grid-column: 1; font-size: 1.1875rem; font-weight: 650; color: var(--text); line-height: 1.35; }
.next-desc { grid-column: 1; font-size: 0.9375rem; color: var(--text-muted); }
.next-arrow { grid-column: 2; grid-row: 1 / span 3; font-size: 1.4rem; color: var(--accent); }
.prev-link { margin-top: 14px; font-size: 0.9rem; }
.prev-link a { color: var(--text-muted); }
.prev-link a:hover { color: var(--accent); }

/* ---- Landing page ---- */
.splash { flex: 1; }
.wrap { max-width: 1200px; margin: 0 auto; padding: 0 28px; }
.band { padding: 88px 0; border-top: 1px solid var(--border); }
.band:first-child { border-top: 0; }
.band-subtle { background: var(--bg-subtle); }
.band-title { font-size: clamp(1.625rem, 1.2rem + 1.2vw, 2.125rem); line-height: 1.2; letter-spacing: -0.02em; font-weight: 700; color: var(--text); }
.band-lead { margin-top: 10px; font-size: 1.125rem; line-height: 1.6; color: var(--text-muted); max-width: 62ch; }
/* Silicon panels (hero + closing band) stay dark in both themes */
.silicon {
  --s-bg: #07090b; --s-line: rgba(232, 181, 61, 0.055); --s-text: #f4f5f7; --s-muted: #a3acb8;
  --s-gold: #e8b53d; --s-gold-hi: #f3c862; --s-cyan: #5cc8d8;
  position: relative; isolation: isolate; overflow: hidden; color: var(--s-muted);
  background-color: var(--s-bg);
  background-image:
    radial-gradient(60rem 30rem at 78% 42%, rgba(232, 181, 61, 0.10), transparent 62%),
    radial-gradient(40rem 26rem at 10% 110%, rgba(92, 200, 216, 0.07), transparent 60%),
    linear-gradient(var(--s-line) 1px, transparent 1px),
    linear-gradient(90deg, var(--s-line) 1px, transparent 1px);
  background-size: auto, auto, 40px 40px, 40px 40px;
  border-top: 0; border-bottom: 1px solid #1a2027;
}
.silicon a:not(.btn) { color: var(--s-gold); }
.silicon :focus-visible { outline-color: var(--s-gold); }
.silicon .btn-primary { background: var(--s-gold); color: #16110a; }
.silicon .btn-primary:hover { background: var(--s-gold-hi); color: #16110a; }
.silicon .btn-secondary { background: rgba(255, 255, 255, 0.04); color: var(--s-text); border-color: rgba(255, 255, 255, 0.18); }
.silicon .btn-secondary:hover { background: rgba(255, 255, 255, 0.09); color: var(--s-text); border-color: rgba(255, 255, 255, 0.32); }
.hero { padding: 84px 0 96px; }
.hero-grid { display: grid; grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr); gap: 56px; align-items: center; }
.kicker { display: inline-flex; align-items: center; gap: 10px; font-size: 0.875rem; font-weight: 600; color: var(--s-cyan, var(--cyan)); margin-bottom: 18px; letter-spacing: 0.01em; }
.kicker::before { content: ""; width: 22px; height: 1px; background: currentColor; opacity: 0.7; }
.hero h1 {
  font-size: clamp(2.125rem, 1.2rem + 2.2vw, 2.9rem); line-height: 1.08; letter-spacing: -0.03em;
  font-weight: 750; color: var(--s-text); text-wrap: balance;
}
.hero h1 .gold { color: var(--s-gold); }
.hero-lead { margin-top: 22px; font-size: 1.1875rem; line-height: 1.6; color: var(--s-muted); max-width: 52ch; }
.hero-actions { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 34px; }
.proof-chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 30px; list-style: none; }
.proof-chips li {
  display: inline-flex; align-items: center; gap: 8px; padding: 6px 12px; border-radius: 999px;
  font-size: 0.84375rem; font-weight: 600; color: var(--s-text);
  background: rgba(255, 255, 255, 0.035); border: 1px solid rgba(255, 255, 255, 0.10);
  font-variant-numeric: tabular-nums;
}
.proof-chips li::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: var(--s-gold); box-shadow: 0 0 0 3px rgba(232, 181, 61, 0.18); }
.proof-chips li.ok::before { background: #56c98f; box-shadow: 0 0 0 3px rgba(86, 201, 143, 0.18); }
.proof-chips li.via::before { background: var(--s-cyan); box-shadow: 0 0 0 3px rgba(92, 200, 216, 0.18); }
.hero-figure {
  position: relative; padding: 14px; border-radius: 18px; background: #050607;
  border: 1px solid rgba(232, 181, 61, 0.22);
  box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.6), 0 30px 80px -20px rgba(0, 0, 0, 0.8), 0 0 90px -30px rgba(232, 181, 61, 0.35);
}
.hero-figure::before, .hero-figure::after {
  content: ""; position: absolute; width: 18px; height: 18px; border-color: rgba(232, 181, 61, 0.65); border-style: solid; pointer-events: none;
}
.hero-figure::before { top: -7px; left: -7px; border-width: 1.5px 0 0 1.5px; }
.hero-figure::after { bottom: -7px; right: -7px; border-width: 0 1.5px 1.5px 0; }
.die-viewport { position: relative; display: block; overflow: hidden; border-radius: 9px; aspect-ratio: 1800 / 1273; background: #000; }
.die-viewport img { width: 100%; height: 100%; object-fit: cover; display: block; transform-origin: 60% 45%; }
.die-viewport .open-hint {
  position: absolute; right: 12px; bottom: 12px; padding: 6px 11px; border-radius: 8px;
  font-size: 0.8125rem; font-weight: 600; color: #f4f5f7; background: rgba(6, 8, 10, 0.78);
  border: 1px solid rgba(255, 255, 255, 0.14); opacity: 0; transform: translateY(4px); transition: opacity 0.2s, transform 0.2s;
}
.die-viewport:hover .open-hint, .die-viewport:focus-visible .open-hint { opacity: 1; transform: none; }
.hero-figure figcaption { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; color: #8f99a6; font-size: 0.8125rem; padding: 12px 4px 0; }
.hero-figure figcaption b { color: #d8dde4; font-weight: 600; }
@media (prefers-reduced-motion: no-preference) {
  .die-viewport img { animation: die-drift 36s ease-in-out infinite alternate; }
  .die-viewport:hover img { animation-play-state: paused; }
}
@keyframes die-drift {
  0%   { transform: scale(1.02) translate(0, 0); }
  50%  { transform: scale(1.16) translate(-3%, -2%); }
  100% { transform: scale(1.08) translate(2.5%, 1.5%); }
}
.closing { padding: 88px 0; text-align: center; border-bottom: 0; }
.closing h2 { font-size: clamp(1.625rem, 1.2rem + 1.3vw, 2.25rem); line-height: 1.2; letter-spacing: -0.02em; font-weight: 700; color: var(--s-text); text-wrap: balance; }
.closing p { margin: 14px auto 0; max-width: 56ch; font-size: 1.0625rem; color: var(--s-muted); }
.closing .hero-actions { justify-content: center; }

.path-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 20px; margin-top: 36px; }
.path-card {
  display: flex; flex-direction: column; gap: 10px; padding: 26px 24px 22px;
  border: 1px solid var(--border); border-radius: 14px; background: var(--bg); color: var(--text-body);
  box-shadow: var(--shadow-sm); transition: border-color 0.15s ease, transform 0.15s ease;
}
.path-card:hover { border-color: var(--accent-border); text-decoration: none; color: var(--text-body); transform: translateY(-3px); box-shadow: var(--shadow-md); }
.path-card:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; border-radius: 14px; }
.path-icon { width: 40px; height: 40px; border-radius: 10px; display: inline-flex; align-items: center; justify-content: center; background: var(--accent-soft); color: var(--accent); border: 1px solid var(--accent-border); }
.path-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.path-meta { align-self: flex-start; font-size: 0.8125rem; font-weight: 600; color: var(--text-muted); background: var(--bg-muted); padding: 3px 10px; border-radius: 999px; }
.path-card h3 { font-size: 1.375rem; font-weight: 700; color: var(--text); letter-spacing: -0.015em; margin-top: 4px; }
.path-card p { font-size: 1rem; line-height: 1.6; flex: 1; }
.path-go { font-weight: 600; color: var(--accent); font-size: 0.96875rem; }

.steps { list-style: none; display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 16px; margin-top: 40px; counter-reset: step; }
.step { position: relative; padding: 22px 18px 20px; background: var(--bg); border: 1px solid var(--border); border-radius: 14px; display: flex; flex-direction: column; gap: 6px; }
.step-num {
  display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 30px; border-radius: 50%;
  background: var(--cyan-soft); color: var(--cyan); font-weight: 700; font-size: 0.9375rem; margin-bottom: 8px;
  border: 1px solid var(--cyan-border);
}
.step { transition: border-color 0.15s ease, transform 0.15s ease; }
.step:hover { border-color: var(--cyan-border); transform: translateY(-2px); }
.step + .step::before {
  content: ""; position: absolute; top: 37px; left: -17px; width: 17px; height: 1px; background: var(--cyan-border);
}
.step h3 { font-size: 1.0625rem; font-weight: 700; color: var(--text); line-height: 1.3; }
.step-tech { font-size: 0.8125rem; font-weight: 600; color: var(--text-muted); letter-spacing: 0.01em; }
.step p.step-desc { font-size: 0.9375rem; line-height: 1.55; color: var(--text-body); flex: 1; margin-top: 4px; }
.step a { font-size: 0.875rem; font-weight: 600; margin-top: 6px; }
.band-more { margin-top: 28px; font-size: 1rem; }
.why-text { margin-top: 18px; font-size: 1.125rem; line-height: 1.75; color: var(--text); max-width: 74ch; }
.why-sign { margin-top: 14px; font-size: 0.9375rem; font-weight: 600; color: var(--text-muted); }
.flow-figure { margin: 36px 0 0; }
.flow-figure img { display: block; width: 100%; height: auto; border-radius: 18px; }
.demo-figure { margin: 36px auto 0; max-width: 800px; }
.demo-figure img { display: block; width: 100%; height: auto; border-radius: 14px; border: 1px solid var(--border); }
.demo-figure figcaption { margin-top: 10px; font-size: 0.875rem; line-height: 1.6; color: var(--text-muted); }

.proof-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 0; margin-top: 40px; border: 1px solid var(--border); border-radius: 14px; overflow: hidden; background: var(--bg); }
.stat { padding: 26px 24px; border-left: 1px solid var(--border); position: relative; }
.stat::before { content: ""; position: absolute; left: 24px; top: 0; width: 28px; height: 2px; background: var(--accent); }
.stat:first-child { border-left: 0; }
.stat-num { font-size: clamp(2rem, 1.4rem + 1.6vw, 2.75rem); font-weight: 700; letter-spacing: -0.03em; color: var(--text); line-height: 1.1; font-variant-numeric: tabular-nums; white-space: nowrap; }
.stat-num .unit { font-size: 0.5em; font-weight: 650; letter-spacing: 0; margin-left: 4px; color: var(--text-muted); }
.stat-num sup { font-size: 0.4em; vertical-align: super; margin-left: 2px; }
.stat-num sup a { color: var(--accent); }
.stat-label { margin-top: 8px; font-size: 0.9375rem; color: var(--text-muted); line-height: 1.45; }
.proof-foot { display: grid; grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr); gap: 40px; margin-top: 28px; align-items: start; }
.proof-foot p { font-size: 0.96875rem; line-height: 1.65; }
.cite-line { color: var(--text-muted); font-size: 0.875rem !important; }
.footnote { margin-top: 18px; font-size: 0.8125rem !important; color: var(--text-muted); line-height: 1.6; max-width: 90ch; }

.cite-grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.1fr); gap: 48px; align-items: start; }
.cite-grid p { margin-top: 12px; font-size: 1rem; line-height: 1.7; max-width: 56ch; }
.cite-grid h3 { font-size: 1rem; font-weight: 650; color: var(--text); margin-bottom: 10px; }
.cite-grid .code-wrap { margin: 0; background: var(--bg); }
.link-row { display: flex; flex-wrap: wrap; gap: 6px 18px; margin-top: 16px; font-weight: 600; font-size: 0.96875rem; }

/* ---- Footer ---- */
.site-footer { border-top: 1px solid var(--border); color: var(--text-muted); font-size: 0.875rem; }
.site-footer .footer-inner { max-width: 1440px; margin: 0 auto; padding: 22px 28px; display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px 24px; }
.site-footer a { color: var(--text-muted); }
.site-footer a:hover { color: var(--accent); }

/* ---- Search ---- */
.search-backdrop { position: fixed; inset: 0; z-index: 80; display: none; align-items: flex-start; justify-content: center; padding: 10vh 16px 16px; background: var(--scrim); }
.search-backdrop.open { display: flex; }
.search-box { width: 100%; max-width: 640px; background: var(--bg); border: 1px solid var(--border); border-radius: 14px; overflow: hidden; box-shadow: var(--shadow-md); }
.search-field { display: flex; align-items: center; gap: 10px; padding: 0 16px; border-bottom: 1px solid var(--border); color: var(--text-muted); }
.search-input { flex: 1; height: 56px; border: 0; background: transparent; color: var(--text); font: inherit; font-size: 1.0625rem; outline: none; }
.search-results { list-style: none; max-height: 60vh; overflow-y: auto; padding: 6px; }
.search-results a { display: block; padding: 10px 12px; border-radius: 9px; color: var(--text-body); }
.search-results a:hover, .search-results a.sel { background: var(--accent-soft); text-decoration: none; }
.sr-sec { font-size: 0.75rem; font-weight: 600; color: var(--text-muted); }
.sr-title { font-weight: 600; color: var(--text); margin-top: 1px; }
.sr-snip { font-size: 0.875rem; color: var(--text-muted); margin-top: 2px; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.sr-empty { padding: 18px 14px; color: var(--text-muted); font-size: 0.9375rem; }
.search-hint { display: flex; gap: 14px; padding: 8px 16px; border-top: 1px solid var(--border); font-size: 0.75rem; color: var(--text-muted); }

.scrim { display: none; }

/* ---- Responsive ---- */
@media (max-width: 1240px) {
  .main { grid-template-columns: minmax(0, 1fr); padding: 36px 40px 88px; }
  .toc { display: none; }
  .toc-inline { display: block; }
  .search-btn { min-width: 0; }
}
@media (max-width: 1100px) {
  .steps { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .step + .step::before { display: none; }
  .proof-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .stat:nth-child(3) { border-left: 0; }
  .stat:nth-child(n+3) { border-top: 1px solid var(--border); }
  .top-nav a.optional { display: none; }
  .star-label { display: none; }
  .star-btn { padding: 0 10px; }
}
@media (max-width: 960px) {
  .layout { grid-template-columns: minmax(0, 1fr); }
  .menu-btn { display: inline-flex; }
  .top-nav { display: none; }
  .sidebar {
    position: fixed; top: var(--header-h); left: 0; bottom: 0; z-index: 60; width: min(320px, 86vw); height: auto;
    background: var(--bg); border-right: 1px solid var(--border); box-shadow: var(--shadow-md);
    transform: translateX(-102%); visibility: hidden; transition: transform 0.2s ease, visibility 0.2s;
  }
  body.nav-open .sidebar { transform: none; visibility: visible; }
  body.nav-open .scrim { display: block; position: fixed; inset: var(--header-h) 0 0 0; z-index: 55; background: var(--scrim); }
  .hero-grid, .proof-foot, .cite-grid { grid-template-columns: minmax(0, 1fr); gap: 36px; }
  .step + .step::before { display: none; }
  .path-grid { grid-template-columns: minmax(0, 1fr); }
  .band { padding: 64px 0; }
  .hero { padding: 48px 0 64px; }
}
@media (min-width: 961px) {
  .splash-page .sidebar { display: none; }
}
@media (max-width: 640px) {
  .topbar-inner { padding: 0 14px; gap: 10px; }
  .main { padding: 24px 18px 72px; }
  .wrap { padding: 0 18px; }
  .search-btn .search-label, .search-btn kbd { display: none; }
  .search-btn { padding: 0 10px; height: 36px; width: 38px; justify-content: center; }
  .star-label { display: none; }
  .star-btn { padding: 0 10px; }
  .steps { grid-template-columns: minmax(0, 1fr); }
  .proof-grid { grid-template-columns: minmax(0, 1fr); }
  .stat { border-left: 0 !important; }
  .stat + .stat { border-top: 1px solid var(--border); }
  .summary-row { grid-template-columns: minmax(0, 1fr); }
  .article { font-size: 1rem; }
  .filter-bar { flex-wrap: wrap; }
  .next-card { grid-template-columns: minmax(0, 1fr); }
  .next-arrow { display: none; }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { transition: none !important; animation: none !important; scroll-behavior: auto !important; }
  .path-card:hover { transform: none; }
}
@media print {
  .topbar, .sidebar, .toc, .toc-inline, .next-step, .site-footer, .search-backdrop { display: none !important; }
  .layout, .main { display: block; padding: 0; }
}
"""

THEME_BOOT = (
    "<script>(function(){var t='dark';try{var s=localStorage.getItem('auto_eda_theme');"
    "if(s==='dark'||s==='light')t=s;}catch(e){}document.documentElement.setAttribute('data-theme',t);})();</script>"
)

SITE_JS = r"""
(function () {
  "use strict";
  var root = document.documentElement;
  var body = document.body;

  // Theme toggle (dark is the default; the choice persists)
  var themeBtn = document.getElementById("themeBtn");
  function isDark() { return root.getAttribute("data-theme") !== "light"; }
  function syncTheme() {
    if (!themeBtn) return;
    themeBtn.setAttribute("aria-label", isDark() ? "Switch to light theme" : "Switch to dark theme");
    themeBtn.setAttribute("title", isDark() ? "Light theme" : "Dark theme");
  }
  syncTheme();
  if (themeBtn) themeBtn.addEventListener("click", function () {
    var next = isDark() ? "light" : "dark";
    root.setAttribute("data-theme", next);
    try { localStorage.setItem("auto_eda_theme", next); } catch (e) {}
    syncTheme();
  });

  // Mobile navigation drawer
  var menuBtn = document.getElementById("menuBtn");
  var sidebar = document.getElementById("sidebar");
  var scrim = document.getElementById("scrim");
  function setNav(open) {
    body.classList.toggle("nav-open", open);
    if (menuBtn) {
      menuBtn.setAttribute("aria-expanded", open ? "true" : "false");
      menuBtn.setAttribute("aria-label", open ? "Close navigation" : "Open navigation");
    }
    if (open && sidebar) {
      var act = sidebar.querySelector(".nav-link.active") || sidebar.querySelector("a");
      if (act) act.focus({ preventScroll: true });
    }
  }
  if (menuBtn) menuBtn.addEventListener("click", function () { setNav(!body.classList.contains("nav-open")); });
  if (scrim) scrim.addEventListener("click", function () { setNav(false); });
  if (sidebar) sidebar.querySelectorAll("a").forEach(function (a) { a.addEventListener("click", function () { setNav(false); }); });
  if (sidebar) {
    var act = sidebar.querySelector(".nav-link.active");
    if (act && act.scrollIntoView && window.innerWidth > 960) act.scrollIntoView({ block: "center" });
  }

  // Copy buttons
  document.querySelectorAll(".copy-btn").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var code = btn.closest(".code-wrap").querySelector("code").innerText;
      var done = function () {
        btn.textContent = "Copied";
        setTimeout(function () { btn.textContent = "Copy"; }, 1400);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(code).then(done, function () {});
      } else {
        var ta = document.createElement("textarea");
        ta.value = code; document.body.appendChild(ta); ta.select();
        try { document.execCommand("copy"); done(); } catch (e) {}
        ta.remove();
      }
    });
  });

  // Hard-rules table filter (filters the table that follows the filter box)
  var ruleFilter = document.getElementById("ruleFilterInput");
  if (ruleFilter) {
    var bar = ruleFilter.closest(".filter-bar");
    var wrap = bar && bar.nextElementSibling;
    var rows = wrap ? wrap.querySelectorAll("tbody tr") : [];
    var count = document.getElementById("ruleFilterCount");
    var apply = function () {
      var q = ruleFilter.value.trim().toLowerCase();
      var shown = 0;
      rows.forEach(function (tr) {
        var hit = !q || tr.innerText.toLowerCase().indexOf(q) !== -1;
        tr.style.display = hit ? "" : "none";
        if (hit) shown++;
      });
      if (count) count.textContent = shown + " of " + rows.length + " rows";
    };
    ruleFilter.addEventListener("input", apply);
    apply();
  }

  // "On this page" scroll spy
  var tocLinks = Array.prototype.slice.call(document.querySelectorAll(".toc a"));
  if (tocLinks.length && "IntersectionObserver" in window) {
    var map = {};
    tocLinks.forEach(function (a) { map[decodeURIComponent(a.getAttribute("href").slice(1))] = a; });
    var visible = {};
    var obs = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) { visible[en.target.id] = en.isIntersecting; });
      var heads = Object.keys(map).map(function (id) { return document.getElementById(id); }).filter(Boolean);
      var current = null;
      for (var i = 0; i < heads.length; i++) {
        if (heads[i].getBoundingClientRect().top < 140) current = heads[i].id;
      }
      if (!current && heads.length) current = heads[0].id;
      tocLinks.forEach(function (a) { a.classList.remove("active"); });
      if (current && map[current]) map[current].classList.add("active");
    }, { rootMargin: "-60px 0px -70% 0px", threshold: [0, 1] });
    Object.keys(map).forEach(function (id) { var el = document.getElementById(id); if (el) obs.observe(el); });
  }

  // Glossary tooltips (styled; falls back to the native title attribute without JS)
  var gl = document.querySelectorAll("a.gloss");
  if (gl.length) {
    var tip = document.createElement("div");
    tip.className = "gloss-tip"; tip.id = "glossTip"; tip.setAttribute("role", "tooltip");
    document.body.appendChild(tip);
    gl.forEach(function (a) {
      var ab = a.querySelector("abbr");
      if (!ab) return;
      var text = ab.getAttribute("title");
      var show = function () {
        ab.removeAttribute("title");
        tip.textContent = text;
        tip.classList.add("show");
        a.setAttribute("aria-describedby", "glossTip");
        var r = a.getBoundingClientRect();
        var tw = tip.offsetWidth, th = tip.offsetHeight;
        var left = Math.max(8, Math.min(r.left, window.innerWidth - tw - 8));
        var top = r.bottom + 8;
        if (top + th > window.innerHeight - 8) top = r.top - th - 8;
        tip.style.left = (left + window.scrollX) + "px";
        tip.style.top = (top + window.scrollY) + "px";
      };
      var hide = function () {
        ab.setAttribute("title", text);
        tip.classList.remove("show");
        a.removeAttribute("aria-describedby");
      };
      a.addEventListener("mouseenter", show);
      a.addEventListener("mouseleave", hide);
      a.addEventListener("focus", show);
      a.addEventListener("blur", hide);
    });
  }

  // Search (/ or Ctrl+K)
  var modal = document.getElementById("searchBackdrop");
  var input = document.getElementById("searchInput");
  var list = document.getElementById("searchResults");
  var openBtn = document.getElementById("searchOpenBtn");
  var indexData = null, sel = -1, lastFocus = null;
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function ensureIndex() {
    if (indexData) return Promise.resolve(indexData);
    return fetch(body.dataset.root + "assets/search_index.json").then(function (r) { return r.json(); })
      .then(function (d) { indexData = d; return d; });
  }
  function score(item, terms) {
    var t = item.title.toLowerCase(), s = 0;
    for (var i = 0; i < terms.length; i++) {
      if (t === terms[i]) s += 40;
      else if (t.indexOf(terms[i]) === 0) s += 20;
      else if (t.indexOf(terms[i]) !== -1) s += 10;
    }
    if (item.section === "Glossary") s += 2;
    return s;
  }
  function renderResults(q) {
    ensureIndex().then(function (data) {
      var terms = q.toLowerCase().split(/\s+/).filter(Boolean);
      var matches;
      if (!terms.length) {
        matches = data.filter(function (it) { return it.top; });
      } else {
        matches = data.filter(function (it) {
          var hay = (it.title + " " + it.section + " " + it.body).toLowerCase();
          return terms.every(function (t) { return hay.indexOf(t) !== -1; });
        }).map(function (it) { return [score(it, terms), it]; })
          .sort(function (a, b) { return b[0] - a[0]; }).map(function (x) { return x[1]; });
      }
      matches = matches.slice(0, 20);
      sel = matches.length ? 0 : -1;
      list.innerHTML = matches.map(function (m, i) {
        return '<li><a href="' + esc(body.dataset.root + m.url) + '"' + (i === 0 ? ' class="sel"' : "") + '>' +
          '<div class="sr-sec">' + esc(m.section) + '</div><div class="sr-title">' + esc(m.title) + '</div>' +
          (m.snippet ? '<div class="sr-snip">' + esc(m.snippet) + '</div>' : "") + '</a></li>';
      }).join("") || '<li class="sr-empty">No results. Try an error code such as PDN-0179, or a term such as DRC.</li>';
    });
  }
  function moveSel(d) {
    var items = list.querySelectorAll("a");
    if (!items.length) return;
    if (sel >= 0 && items[sel]) items[sel].classList.remove("sel");
    sel = (sel + d + items.length) % items.length;
    items[sel].classList.add("sel");
    items[sel].scrollIntoView({ block: "nearest" });
  }
  function openSearch() {
    if (!modal) return;
    lastFocus = document.activeElement;
    modal.classList.add("open");
    input.value = "";
    input.focus();
    renderResults("");
  }
  function closeSearch() {
    if (!modal) return;
    modal.classList.remove("open");
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }
  if (openBtn) openBtn.addEventListener("click", openSearch);
  if (modal) modal.addEventListener("click", function (e) { if (e.target === modal) closeSearch(); });
  if (input) {
    input.addEventListener("input", function () { renderResults(input.value); });
    input.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown") { e.preventDefault(); moveSel(1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); moveSel(-1); }
      else if (e.key === "Enter") {
        var items = list.querySelectorAll("a");
        if (sel >= 0 && items[sel]) { e.preventDefault(); window.location.href = items[sel].href; closeSearch(); }
      }
    });
  }
  window.addEventListener("keydown", function (e) {
    var tag = (document.activeElement && document.activeElement.tagName) || "";
    var typing = tag === "INPUT" || tag === "TEXTAREA" || (document.activeElement && document.activeElement.isContentEditable);
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openSearch(); }
    else if (e.key === "/" && !typing) { e.preventDefault(); openSearch(); }
    else if (e.key === "Escape") {
      if (modal && modal.classList.contains("open")) closeSearch();
      else if (body.classList.contains("nav-open")) { setNav(false); if (menuBtn) menuBtn.focus(); }
    }
  });
})();
"""

ICON_LOGO = (
    '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" aria-hidden="true">'
    '<rect x="5" y="5" width="14" height="14" rx="2.5" stroke="currentColor" stroke-width="1.8"/>'
    '<rect x="9" y="9" width="6" height="6" rx="1" fill="currentColor"/>'
    '<path d="M9 2v3M15 2v3M9 19v3M15 19v3M2 9h3M2 15h3M19 9h3M19 15h3" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>'
    "</svg>"
)
ICON_SEARCH = (
    '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">'
    '<circle cx="11" cy="11" r="7" stroke="currentColor" stroke-width="2"/>'
    '<path d="m20 20-3.5-3.5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>'
)
ICON_STAR = (
    '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true">'
    '<path d="m12 3.2 2.7 5.5 6 .9-4.35 4.25 1.03 6L12 17l-5.38 2.85 1.03-6L3.3 9.6l6-.9L12 3.2Z" '
    'stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>'
)
ICON_EYE = (
    '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">'
    '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/>'
    '<circle cx="12" cy="12" r="3" stroke="currentColor" stroke-width="1.8"/></svg>'
)
ICON_PLAY = (
    '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">'
    '<path d="M4 6.5h16M4 12h9M4 17.5h6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>'
    '<path d="m16 14 5 3-5 3v-6Z" fill="currentColor"/></svg>'
)
ICON_CHIP_SM = (
    '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">'
    '<rect x="6" y="6" width="12" height="12" rx="2" stroke="currentColor" stroke-width="1.8"/>'
    '<path d="M10 2.5V6M14 2.5V6M10 18v3.5M14 18v3.5M2.5 10H6M2.5 14H6M18 10h3.5M18 14h3.5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>'
    '<path d="m9.5 12 1.8 1.8 3.2-3.6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>'
)
ICON_MENU = (
    '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">'
    '<path d="M4 7h16M4 12h16M4 17h16" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>'
)
ICON_THEME = (
    '<svg class="i-moon" width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">'
    '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round"/></svg>'
    '<svg class="i-sun" width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">'
    '<circle cx="12" cy="12" r="4" stroke="currentColor" stroke-width="1.9"/>'
    '<path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4" '
    'stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/></svg>'
)


# ---------------------------------------------------------------------------------------------
# Page shell
# ---------------------------------------------------------------------------------------------

class Site:
    """Build-time context shared by every page."""

    def __init__(self) -> None:
        self.pages = build_registry()
        self.by_out = {p["out"]: p for p in self.pages}
        self.seq = [p for p in self.pages if not p.get("external")]
        self.gloss_entries: List[Dict[str, Any]] = []
        self.start_target = "start/primer.html" if "start/primer.html" in self.by_out else "start/quickstart.html"

    def groups(self) -> List[Tuple[str, List[Dict[str, Any]]]]:
        out: List[Tuple[str, List[Dict[str, Any]]]] = []
        for p in self.pages:
            if not out or out[-1][0] != p["group"]:
                out.append((p["group"], []))
            out[-1][1].append(p)
        return out

    def group_landing(self, group: str) -> str:
        if group == GROUP_START:
            return self.start_target
        for p in self.pages:
            if p["group"] == group:
                return p["out"]
        return "index.html"


def reading_minutes(body_html: str) -> int:
    text = re.sub(r"<pre.*?</pre>", " ", body_html, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    words = len(re.findall(r"\w+", text))
    return max(1, int(round(words / 230.0)))


def render_page(
    site: Site,
    out_rel: str,
    title: str,
    body_html: str,
    toc: List[Tuple[int, str, str]],
    edit_url: Optional[str] = None,
    splash: bool = False,
    gloss: bool = True,
    description: str = "",
) -> str:
    depth = len([p for p in os.path.dirname(out_rel).split("/") if p])
    root_prefix = "../" * depth if depth else "./"

    def rel(target: str) -> str:
        t_path, _, anc = target.partition("#")
        return rel_from(out_rel, t_path) + (f"#{anc}" if anc else "")

    page = site.by_out.get(out_rel)
    cur_group = page["group"] if page else None

    # Sidebar
    nav_html: List[str] = []
    for gtitle, items in site.groups():
        lis = []
        for p in items:
            active = p["out"] == out_rel
            num = f'<span class="nav-num">{p["num"]}</span>' if p.get("num") else ""
            ext = '<span class="nav-ext" aria-hidden="true">&#8599;</span>' if p.get("external") else ""
            cur = ' aria-current="page"' if active else ""
            lis.append(
                f'<li><a class="nav-link{" active" if active else ""}" href="{html.escape(rel(p["out"]))}"{cur}>'
                f'{num}<span>{html.escape(p["label"])}</span>{ext}</a></li>'
            )
        nav_html.append(
            f'<div class="nav-group"><p class="nav-title">{html.escape(gtitle)}</p>'
            f'<ul class="nav-list">{"".join(lis)}</ul></div>'
        )

    top_links = [
        (GROUP_START, site.start_target, "Start here", ""),
        (GROUP_EXAMPLES, "benchmarks/tiny-systolic-npu.html", "Examples", ""),
        (GROUP_LEARN, "manual/00-philosophy.html", "Learn the flow", ""),
        (GROUP_REF, "reference/skills.html", "Reference", ""),
        ("viewer", "viewer/index.html", "Chip viewer", " optional"),
    ]
    top_html = "".join(
        f'<a class="{("active" if g == cur_group and not splash else "")}{opt}" href="{html.escape(rel(t))}">{lbl}</a>'
        for g, t, lbl, opt in top_links
    )

    if splash:
        content_html = f'<main id="main" class="splash">{body_html}</main>'
    else:
        if gloss and site.gloss_entries:
            body_html = apply_glossary(body_html, site.gloss_entries, out_rel)
        minutes = reading_minutes(body_html)
        meta_bits = [f"<span>{minutes} min read</span>"]
        if edit_url:
            meta_bits.append('<span class="dot" aria-hidden="true">·</span>')
            meta_bits.append(f'<a href="{html.escape(edit_url)}" target="_blank" rel="noopener">Edit on GitHub</a>')
        meta_html = f'<div class="page-meta">{"".join(meta_bits)}</div>'
        if "</h1>" in body_html:
            body_html = body_html.replace("</h1>", "</h1>\n" + meta_html, 1)
        else:
            body_html = f"<h1>{html.escape(title)}</h1>\n{meta_html}\n{body_html}"

        crumbs = ""
        if page:
            crumbs = (
                '<nav class="crumbs" aria-label="Breadcrumb">'
                f'<a href="{html.escape(rel(site.group_landing(page["group"])))}">{html.escape(page["group"])}</a>'
                '<span aria-hidden="true">›</span>'
                f'<span aria-current="page">{html.escape(page_title(page))}</span></nav>'
            )

        toc_inline = ""
        if toc:
            items = "".join(
                f'<li class="lvl-{lvl}"><a href="#{hid}">{html.escape(toc_label(t))}</a></li>' for lvl, hid, t in toc
            )
            toc_inline = f'<details class="toc-inline"><summary>On this page</summary><ul>{items}</ul></details>'
            if "<!--/lead-->" in body_html:
                body_html = body_html.replace("<!--/lead-->", toc_inline, 1)
            elif "<!--/summary-->" in body_html:
                body_html = body_html.replace("<!--/summary-->", "<!--/summary-->" + toc_inline, 1)
            else:
                body_html = body_html.replace(meta_html, meta_html + toc_inline, 1)

        # Next step / previous
        next_html = ""
        if page and page in site.seq:
            idx = site.seq.index(page)
            prev_p = site.seq[idx - 1] if idx > 0 else None
            next_p = site.seq[idx + 1] if idx + 1 < len(site.seq) else None
            if next_p:
                n_href, n_title, n_desc = next_p["out"], page_title(next_p), next_p["desc"]
            else:
                qs_anchor = slugify("4. Use it on your design")
                n_href, n_title = f"start/quickstart.html#{qs_anchor}", "Use Auto-EDA on your own design"
                n_desc = "Connect your coding agent and point it at your Verilog."
            prev_html = (
                f'<p class="prev-link"><a href="{html.escape(rel(prev_p["out"]))}">&larr; Previous: '
                f'{html.escape(page_title(prev_p))}</a></p>' if prev_p else ""
            )
            next_html = (
                '<nav class="next-step" aria-label="Next step">'
                f'<a class="next-card" href="{html.escape(rel(n_href))}">'
                '<span class="next-k">Next step</span>'
                f'<span class="next-title">{html.escape(n_title)}</span>'
                f'<span class="next-desc">{html.escape(n_desc)}</span>'
                '<span class="next-arrow" aria-hidden="true">&rarr;</span></a>'
                f"{prev_html}</nav>"
            )

        toc_html = ""
        if toc:
            tl = "".join(f'<li><a class="lvl-{lvl}" href="#{hid}">{html.escape(toc_label(t))}</a></li>' for lvl, hid, t in toc)
            toc_html = f'<aside class="toc" aria-label="On this page"><p class="toc-title">On this page</p><ul>{tl}</ul></aside>'

        content_html = (
            f'<div class="layout">'
            f'<nav class="sidebar" id="sidebar" aria-label="Documentation">{"".join(nav_html)}</nav>'
            f'<div class="scrim" id="scrim"></div>'
            f'<main id="main" class="main{"" if toc else " no-toc"}">'
            f'<article class="article">{crumbs}{body_html}{next_html}</article>{toc_html}</main></div>'
        )

    if splash:
        content_html = (
            f'<nav class="sidebar" id="sidebar" aria-label="Documentation">{"".join(nav_html)}</nav>'
            f'<div class="scrim" id="scrim"></div>' + content_html
        )

    desc = description or (page["desc"] if page else "")
    doc_title = "Auto-EDA: agentic open-source RTL-to-GDS physical-design workflow" if splash else f"{title} — Auto-EDA"
    return f"""<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(doc_title)}</title>
<meta name="description" content="{html.escape(desc or DEFAULT_DESC)}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Auto-EDA">
<meta property="og:title" content="{html.escape(doc_title)}">
<meta property="og:description" content="{html.escape(desc or DEFAULT_DESC)}">
<meta property="og:image" content="{SITE_URL}assets/images/social_preview.png">
<meta name="twitter:card" content="summary_large_image">
<meta name="color-scheme" content="light dark">
{THEME_BOOT}
<link rel="stylesheet" href="{html.escape(rel('assets/site.css'))}">
</head>
<body data-root="{root_prefix}" class="{'splash-page' if splash else 'doc-page'}">
<a class="skip-link" href="#main">Skip to content</a>
<header class="topbar">
  <div class="topbar-inner">
    <button class="icon-btn menu-btn" id="menuBtn" type="button" aria-controls="sidebar" aria-expanded="false" aria-label="Open navigation">{ICON_MENU}</button>
    <a class="brand" href="{html.escape(rel('index.html'))}">{ICON_LOGO}<span>Auto-EDA</span></a>
    <nav class="top-nav" aria-label="Sections">{top_html}</nav>
    <div class="top-actions">
      <button class="search-btn" id="searchOpenBtn" type="button" aria-label="Search the documentation">{ICON_SEARCH}<span class="search-label">Search</span><kbd>/</kbd></button>
      <button class="icon-btn theme-btn" id="themeBtn" type="button" aria-label="Switch to dark theme">{ICON_THEME}</button>
      <a class="star-btn" href="{GITHUB_REPO}" target="_blank" rel="noopener" aria-label="Star Auto-EDA on GitHub (opens in a new tab)">{ICON_STAR}<span class="star-label">Star on GitHub</span></a>
    </div>
  </div>
</header>
{content_html}
<footer class="site-footer">
  <div class="footer-inner">
    <span>Auto-EDA &middot; &copy; 2026 Amir Ghazizadeh &middot; <a href="{GITHUB_BLOB}/LICENSE" target="_blank" rel="noopener">Attribution License</a></span>
    <span>Built with Claude Code and Antigravity. &middot; <a href="{GITHUB_REPO}" target="_blank" rel="noopener">github.com/amir-ghz/Auto-EDA</a></span>
  </div>
</footer>
<div class="search-backdrop" id="searchBackdrop" role="dialog" aria-modal="true" aria-label="Search">
  <div class="search-box">
    <div class="search-field">{ICON_SEARCH}<input class="search-input" id="searchInput" type="search" autocomplete="off" spellcheck="false" placeholder="Search pages, terms, error codes…" aria-label="Search"></div>
    <ul class="search-results" id="searchResults"></ul>
    <div class="search-hint"><span><kbd>&uarr;</kbd> <kbd>&darr;</kbd> to move</span><span><kbd>Enter</kbd> to open</span><span><kbd>Esc</kbd> to close</span></div>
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
    search_idx: List[Dict[str, Any]],
    section: str,
    url: str,
    page_label: str,
    raw_md: str,
    top: bool = False,
    id_prefix: str = "",
) -> None:
    _, body = strip_frontmatter(raw_md)
    chunks = re.split(r"(?m)^##+\s+", body)
    lead = re.sub(r"(?m)^#\s+.*$", "", chunks[0])
    first_snip = md_to_plain(re.sub(r"[#|>]", " ", lead))[:170]
    search_idx.append(dict(section=section, title=page_label, url=url, snippet=first_snip,
                           body=md_to_plain(body)[:2600], top=top))
    base = url.split("#", 1)[0]
    for ch in chunks[1:]:
        lines = ch.splitlines()
        if not lines:
            continue
        htitle = lines[0].strip()
        rest = " ".join(lines[1:])
        search_idx.append(dict(
            section=f"{section} · {page_label}",
            title=md_to_plain(htitle),
            url=f"{base}#{(id_prefix + slugify(htitle)).strip('-')}",
            snippet=md_to_plain(re.sub(r"[#|>]", " ", rest))[:170],
            body=md_to_plain(htitle + " " + rest)[:1600],
        ))


def inject_after_lead(body_html: str, snippet: str) -> str:
    """Insert a snippet after the page's summary callout, or else after the first H1."""
    if "<!--/summary-->" in body_html:
        return body_html.replace("<!--/summary-->", "<!--/summary-->" + snippet + "<!--/lead-->", 1)
    if "</h1>" in body_html:
        return body_html.replace("</h1>", "</h1>" + snippet + "<!--/lead-->", 1)
    return snippet + "<!--/lead-->" + body_html


# ---------------------------------------------------------------------------------------------
# Generated pages
# ---------------------------------------------------------------------------------------------

def quickstart_md(site: Site) -> str:
    primer_line = (
        "- New to chip design? Read [the primer](@primer) first; it explains every step in plain language.\n"
        if "start/primer.html" in site.by_out else ""
    )
    gloss_line = (
        "- Hit an unfamiliar abbreviation? Hover it for a definition, or open the [glossary](@glossary).\n"
        if "start/glossary.html" in site.by_out else ""
    )
    how_line = (
        "- Want the architecture first? Read [09 · How it works](docs/09_HOW_IT_WORKS.md).\n"
        if src_exists("docs/09_HOW_IT_WORKS.md") else ""
    )
    return f"""# Quickstart

> **In plain terms:** There are three ways in. Look at finished chips in your browser, try the small example yourself, or point an AI coding agent at your own design.
>
> **Read this if:** you want to see something work before you read how the flow is built.

## 1. Look — no install

Open the [interactive chip viewer](@viewer). It shows two real routed layouts produced by this flow: the starter NPU (12 blocks) and the MIT Eyeriss replication (195 blocks). Scroll to zoom, drag to pan, and switch metal layers on and off in the left panel.

## 2. Try — simulation in the browser

[Open the repository in GitHub Codespaces]({CODESPACES_URL}). The container installs Icarus Verilog, Yosys, KLayout, numpy and Pillow, then runs the MCP self-test. That is enough to check the starter design in simulation:

```bash
iverilog -g2012 -o /tmp/tb_pe_tile.vvp \\
  examples/tiny_systolic_npu/rtl/sram_macros.v \\
  examples/tiny_systolic_npu/rtl/pe_tile.v \\
  examples/tiny_systolic_npu/sim/tb_pe_tile.v
vvp /tmp/tb_pe_tile.vvp                    # ends with a PASS line
python3 scripts/auto_eda_mcp.py --self-test
```

> [!NOTE]
> Codespaces does **not** include OpenROAD. Placement, routing and the final layout need the OpenROAD-Flow-Scripts (ORFS) container described in the next step.

## 3. Run the full flow locally

You need a Linux machine with Apptainer (or Singularity) and the ORFS container image. [01 · Free toolchain and container](docs/01_TOOLCHAIN.md) explains how to get it.

```bash
git clone https://github.com/amir-ghz/Auto-EDA.git
cd Auto-EDA

# Check the container and simulators, and prepare the patched flow
bash scripts/bootstrap_toolchain.sh --check --sif /path/to/orfs.sif

# Starter NPU: simulation, block layout, chip layout, signoff, die figure
ORFS_SIF=/path/to/orfs.sif bash examples/tiny_systolic_npu/build_all.sh
```

The starter run takes a few minutes (about 2 minutes to a routed layout on a multi-core server). Results land in `examples/tiny_systolic_npu/work/reports/`: simulation logs, the gate checks, a signoff certificate, a LaTeX area table and the die figure. The [starter NPU page](examples/tiny_systolic_npu/README.md) lists every file.

The Eyeriss replication uses the same pattern on a large machine:

```bash
ORFS_SIF=/path/to/orfs.sif NUM_CORES=128 bash examples/eyeriss_168pe/build_all.sh
```

## 4. Use it on your design

Auto-EDA is a set of written procedures (skills), specialist roles (agents) and helper scripts for an AI coding agent. You describe the design and the goal; the agent runs the tools, reads the logs, applies known fixes and stops at five review gates for your approval.

Register the helper scripts as an MCP server (no pip packages needed):

```bash
claude mcp add auto-eda -- python3 "$(pwd)/scripts/auto_eda_mcp.py"
```

- **Claude Code** also loads the skills and agents through the plugin manifest in `.claude-plugin/plugin.json`.
- **Codex, Cursor, Gemini CLI and Antigravity** read [`AGENTS.md`](AGENTS.md) and `skills/*/SKILL.md` when you open the repository.

Then state your intent, for example:

```text
Here is my RTL in rtl/. Target 45 nm and minimize area.
pe_tile should become a hard macro; the two SRAMs are 256x32.
Stop at each gate and show me the evidence before continuing.
```

[00 · Philosophy and review gates](docs/00_PHILOSOPHY.md) explains what the agent is allowed to decide and what it must ask you about.

## Where to go next

{primer_line}{gloss_line}- See what the full flow produces: [Starter NPU](examples/tiny_systolic_npu/README.md) and [MIT Eyeriss replication](examples/eyeriss_168pe/README.md).
{how_line}- Errors during routing? The [hard rules](docs/03_HARD_RULES.md) page maps symptoms to fixes.
"""


def build_landing(site: Site, hero_img: Tuple[str, int, int]) -> str:
    q = "start/quickstart.html"
    try_anchor = slugify("2. Try — simulation in the browser")
    use_anchor = slugify("4. Use it on your design")
    img_src, img_w, img_h = hero_img
    cff_title = "Auto-EDA: An Agentic Open-Source RTL-to-GDS Physical-Design Workflow"
    if src_exists("CITATION.cff"):
        m = re.search(r'(?m)^title:\s*"?(.*?)"?\s*$', read_src("CITATION.cff"))
        if m:
            cff_title = m.group(1)
    bibtex = (
        "@software{ghazizadeh2026autoeda,\n"
        "  author = {Ghazizadeh, Amir},\n"
        f"  title  = {{{cff_title}}},\n"
        "  year   = {2026},\n"
        "  url    = {https://github.com/amir-ghz/Auto-EDA}\n"
        "}"
    )
    steps = [
        ("Check in simulation", "RTL verification",
         "Prove each block gives the right answer, bit for bit, against a reference model before any layout work.",
         "reference/skills.html#skill-rtl-verify", "rtl-verify skill"),
        ("Build each block once", "Block hardening",
         "Lay out each repeated block on its own and save a compact outline the chip can reuse many times.",
         "reference/skills.html#skill-block-harden", "block-harden skill"),
        ("Place on the chip", "Chip assembly",
         "Arrange blocks and memories on the die and check that everything fits, with room left for wiring.",
         "reference/skills.html#skill-chip-assemble", "chip-assemble skill"),
        ("Wire it and fix routing", "Place and route",
         "Connect every pin. When routing jams, the agent matches the error to a known fix and runs again.",
         "manual/03-hard-rules.html", "The fix map"),
        ("Audit and draw", "Signoff and die figure",
         "Re-check area, timing and design rules independently, then draw the die picture from the real layout.",
         "reference/skills.html#skill-area-audit", "area-audit skill"),
    ]
    steps_html = "".join(
        f'<li class="step"><span class="step-num" aria-hidden="true">{k}</span>'
        f'<h3>{html.escape(a)}</h3><p class="step-tech">{html.escape(b)}</p>'
        f'<p class="step-desc">{html.escape(c)}</p>'
        f'<a href="{d}">{html.escape(e)} &rarr;</a></li>'
        for k, (a, b, c, d, e) in enumerate(steps, 1)
    )
    return f"""
<section class="band hero silicon" aria-labelledby="hero-title">
  <div class="wrap hero-grid">
    <div class="hero-copy">
      <p class="kicker">Agentic &middot; open-source RTL-to-GDS</p>
      <h1 id="hero-title">An AI coding agent that takes your RTL to a <span class="gold">DRC&#8209;clean chip layout</span></h1>
      <p class="hero-lead">Auto-EDA is an agentic, fully open-source physical-design workflow. The agent drives Yosys, OpenROAD and KLayout on your synthesizable Verilog, reads the logs, fixes routing congestion from a written rule book, and stops for your approval at five gates. No commercial PDK or tool license is needed.</p>
      <div class="hero-actions">
        <a class="btn btn-primary" href="{site.start_target}">Start here</a>
        <a class="btn btn-secondary" href="viewer/index.html">Open the chip viewer</a>
      </div>
      <ul class="proof-chips" aria-label="Results of the MIT Eyeriss replication">
        <li class="ok">0 design-rule violations</li>
        <li class="via">195 blocks</li>
        <li>&minus;0.18% vs published area</li>
      </ul>
    </div>
    <figure class="hero-figure">
      <a class="die-viewport" href="viewer/index.html?design=eyeriss_168pe" aria-label="Open the Eyeriss layout in the chip viewer">
        <img src="{img_src}" width="{img_w}" height="{img_h}" alt="Die shot of the MIT Eyeriss replication: a 12 by 14 grid of processing elements above a row of memory banks, drawn from the routed 45 nm layout" fetchpriority="high">
        <span class="open-hint" aria-hidden="true">Explore layer by layer &rarr;</span>
      </a>
      <figcaption><span><b>MIT Eyeriss replication</b> &middot; 168 PEs + 27 SRAM banks</span><span>2.9 &times; 2.1 mm &middot; 45 nm &middot; routed layout</span></figcaption>
    </figure>
  </div>
</section>

<section class="band why" id="why" aria-labelledby="why-title">
  <div class="wrap">
    <h2 class="band-title" id="why-title">Why I built this</h2>
    <p class="why-text">I built Auto-EDA as a PhD student, for a problem most hardware researchers eventually hit. I could design an accelerator and simulate it cycle by cycle, but a simulator cannot answer the first questions a reviewer asks: how much area does it take, does it close timing, is the layout DRC-clean? Answering them used to mean a commercial PDK, a commercial tool license and physical-design skills that are not what the research is about, so most of us stop at the simulator and report analytic estimates. Two things have changed. The open toolchain, Yosys and OpenROAD in particular, now takes real RTL to a routed layout with no NDA and no license server. LLM coding agents have become good at the work physical design actually consists of, which is reading tool logs, matching an error to a known failure, changing one setting and running again, many times over. Auto-EDA packages the procedures, the rules that took me days to learn, and the scripts I wrote along the way, so you can point an agent at your RTL, get a layout you can defend, and spend your own time on the design.</p>
    <p class="why-sign">Amir Ghazizadeh</p>
  </div>
</section>

<section class="band band-subtle" id="choose-your-path" aria-labelledby="paths-title">
  <div class="wrap">
    <h2 class="band-title" id="paths-title">Choose your path</h2>
    <p class="band-lead">Three ways in, from zero setup to your own design.</p>
    <div class="path-grid">
      <a class="path-card" href="viewer/index.html">
        <span class="path-head"><span class="path-icon">{ICON_EYE}</span><span class="path-meta">No install</span></span>
        <h3>Look</h3>
        <p>Open the two routed chips in your browser. Zoom in, switch metal layers on and off, and measure distances on the real geometry.</p>
        <span class="path-go">Open the chip viewer &rarr;</span>
      </a>
      <a class="path-card" href="{q}#{try_anchor}">
        <span class="path-head"><span class="path-icon">{ICON_PLAY}</span><span class="path-meta">A few minutes</span></span>
        <h3>Try</h3>
        <p>Run the starter example. Codespaces gives you simulation and synthesis tools in one click; full place-and-route needs the OpenROAD container on a Linux machine.</p>
        <span class="path-go">Quickstart &rarr;</span>
      </a>
      <a class="path-card" href="{q}#{use_anchor}">
        <span class="path-head"><span class="path-icon">{ICON_CHIP_SM}</span><span class="path-meta">Agent setup</span></span>
        <h3>Use on your design</h3>
        <p>Connect Claude Code, Codex, Cursor, Gemini CLI or Antigravity. You describe the design and the goal; the agent runs the flow and stops for your review.</p>
        <span class="path-go">Set up your agent &rarr;</span>
      </a>
    </div>
  </div>
</section>

<section class="band" id="step-by-step" aria-labelledby="steps-title">
  <div class="wrap">
    <h2 class="band-title" id="steps-title">What happens, step by step</h2>
    <p class="band-lead">Every design goes through the same five stages. Each one ends in a check that must pass before the next, slower stage starts.</p>
    <figure class="flow-figure"><img src="assets/images/flow.svg" width="1100" height="548" loading="lazy" alt="The five stages: simulate, harden blocks, assemble, route, sign off, with approval gates G1 to G5 between them. When a run fails, the agent reads the log, matches one of 13 hard rules, applies the written fix and re-runs as parallel trials."></figure>
    <ol class="steps">{steps_html}</ol>
    <p class="band-more"><a href="manual/02-flow.html">Read the full flow in 02 &middot; The five-stage flow &rarr;</a></p>
  </div>
</section>

<section class="band band-subtle" id="proof" aria-labelledby="proof-title">
  <div class="wrap">
    <h2 class="band-title" id="proof-title">Case study: MIT Eyeriss (JSSC 2017)</h2>
    <p class="band-lead">A clean-room implementation of MIT's Eyeriss neural-network accelerator, 168 processing elements and 27 memory banks, taken from Verilog to a routed 45 nm layout with free tools and compared with the published chip.</p>
    <div class="proof-grid">
      <div class="stat"><p class="stat-num">&minus;0.18%<sup><a href="#fn-scale" aria-label="Footnote 1">1</a></sup></p><p class="stat-label">Core area vs. the published chip</p></div>
      <div class="stat"><p class="stat-num">896/896</p><p class="stat-label">Convolution outputs bit-exact against the reference model</p></div>
      <div class="stat"><p class="stat-num">211.62<span class="unit">MHz</span></p><p class="stat-label">Clock reached, against a 200 MHz target</p></div>
      <div class="stat"><p class="stat-num">0</p><p class="stat-label">Router design-rule violations</p></div>
    </div>
    <figure class="demo-figure">
      <a href="viewer/index.html?design=eyeriss_168pe"><img src="assets/images/demo_eyeriss_layers.gif" width="800" height="633" loading="lazy" alt="The routed Eyeriss replica drawn one layer at a time, from transistors up to metal 10, ending with the labeled global buffer, on-chip network and processing-element array"></a>
      <figcaption>The replica drawn one layer at a time from its routed layout. Cells, wiring, clock tree, power grid and block outlines are real geometry; memory-bank interiors, filler tiles and the seal ring are representative textures.</figcaption>
    </figure>
    <div class="proof-foot">
      <div>
        <p>Same array shape, same 108 KB global buffer, same on-chip network and compression scheme as the paper. Every number comes from the routed layout's own reports and is re-checked by an independent audit script.</p>
        <p style="margin-top:14px"><a class="btn btn-secondary sm" href="benchmarks/eyeriss-168pe.html">See the full benchmark &rarr;</a></p>
      </div>
      <p class="cite-line">Published baseline: Y.-H. Chen, T. Krishna, J. S. Emer and V. Sze, &ldquo;Eyeriss: An Energy-Efficient Reconfigurable Accelerator for Deep Convolutional Neural Networks,&rdquo; IEEE JSSC, vol. 52, no. 1, 2017, doi: <a href="https://doi.org/10.1109/JSSC.2016.2616357" target="_blank" rel="noopener">10.1109/JSSC.2016.2616357</a>. Row-stationary dataflow: ISCA 2016, doi: <a href="https://doi.org/10.1145/3007787.3001177" target="_blank" rel="noopener">10.1145/3007787.3001177</a>.</p>
    </div>
    <p class="footnote" id="fn-scale"><sup>1</sup> Core area was measured at 45 nm (5.861 mm&sup2;) and multiplied by (65/45)&sup2; = 2.0864 (12.23 mm&sup2;) to compare with the published 65 nm core (12.25 mm&sup2;); it is the smallest die size in a bracket around 12.25 mm&sup2; that routed cleanly (a &minus;2.2% trial failed on congestion). Measured and scaled values are always reported separately; see <a href="manual/05-area-methodology.html">05 &middot; Measuring area honestly</a>.</p>
  </div>
</section>

<section class="band" id="cite" aria-labelledby="cite-title">
  <div class="wrap cite-grid">
    <div>
      <h2 class="band-title" id="cite-title">Credit and citation</h2>
      <p>Auto-EDA is released by Amir Ghazizadeh under an attribution license. You can use and adapt it in research and commercial work. Credit the author, and cite it in papers.</p>
      <div class="link-row">
        <a href="{GITHUB_REPO}" target="_blank" rel="noopener">Source on GitHub</a>
        <a href="{GITHUB_BLOB}/CITATION.cff" target="_blank" rel="noopener">CITATION.cff</a>
        <a href="{GITHUB_BLOB}/LICENSE" target="_blank" rel="noopener">License</a>
        <a href="manual/08-related-work.html">Related work</a>
      </div>
    </div>
    <div>
      <h3>Cite Auto-EDA</h3>
      {render_code_block(bibtex, "bibtex")}
    </div>
  </div>
</section>

<section class="silicon closing" aria-labelledby="closing-title">
  <div class="wrap">
    <h2 id="closing-title">If this saved you a week of physical design, star the repo.</h2>
    <p>Stars help other researchers find a free path from RTL to layout. Issues and new hard rules are welcome too.</p>
    <div class="hero-actions">
      <a class="btn btn-primary" href="{GITHUB_REPO}" target="_blank" rel="noopener">{ICON_STAR} Star on GitHub</a>
      <a class="btn btn-secondary" href="{q}">Read the quickstart</a>
    </div>
  </div>
</section>
"""


def prepare_hero_image(out_dir: str) -> Tuple[str, int, int]:
    """Write a web-sized hero JPEG when Pillow is available; fall back to the PNG otherwise."""
    src = os.path.join(REPO_ROOT, "docs", "assets", "eyeriss_168pe_die_labeled.png")
    fallback = ("assets/images/eyeriss_168pe_die_labeled.png", 1800, 1273)
    try:
        from PIL import Image  # type: ignore
    except ImportError:
        return fallback
    if not os.path.isfile(src):
        return fallback
    im = Image.open(src).convert("RGB")
    im.thumbnail((1280, 1280))
    dst = os.path.join(out_dir, "assets", "images", "eyeriss_168pe_die_hero.jpg")
    im.save(dst, "JPEG", quality=80, optimize=True, progressive=True)
    return ("assets/images/eyeriss_168pe_die_hero.jpg", im.size[0], im.size[1])


# ---------------------------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------------------------

def build_site(out_dir: str) -> None:
    if os.path.exists(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(os.path.join(out_dir, "assets", "images"), exist_ok=True)
    open(os.path.join(out_dir, ".nojekyll"), "w").close()  # never a CNAME
    write_page(out_dir, "assets/site.css", SITE_CSS.strip() + "\n")
    write_page(out_dir, "assets/site.js", SITE_JS.strip() + "\n")

    assets_dir = os.path.join(REPO_ROOT, "docs", "assets")
    if os.path.isdir(assets_dir):
        for fn in os.listdir(assets_dir):
            if fn.lower().endswith((".png", ".jpg", ".jpeg", ".svg", ".webp", ".gif")):
                shutil.copy2(os.path.join(assets_dir, fn), os.path.join(out_dir, "assets", "images", fn))
        site_assets = os.path.join(assets_dir, "site")
        if os.path.isdir(site_assets):
            shutil.copytree(site_assets, os.path.join(out_dir, "assets", "site"), dirs_exist_ok=True)
    hero = prepare_hero_image(out_dir)

    subprocess.run(
        [sys.executable, os.path.join(REPO_ROOT, "scripts", "export_web_viewer.py"),
         "--bundle-root", os.path.join(REPO_ROOT, "docs", "viewer_data"),
         "--emit-viewer", os.path.join(out_dir, "viewer")],
        check=True,
    )

    site = Site()
    BUILT_PAGES.clear()
    BUILT_PAGES.update(p["out"] for p in site.pages)
    search_idx: List[Dict[str, Any]] = []

    # Glossary first, so every other page can link its terms.
    if "start/glossary.html" in site.by_out:
        g_md = read_src("docs/GLOSSARY.md")
        g_html, g_toc, g_groups = build_glossary_page(g_md, "start/glossary.html")
        site.gloss_entries = glossary_index(g_groups)
        write_page(out_dir, "start/glossary.html", render_page(
            site, "start/glossary.html", "Glossary", g_html, g_toc,
            edit_url=f"{GITHUB_EDIT}/docs/GLOSSARY.md", gloss=False))
        search_idx.append(dict(section=GROUP_START, title="Glossary", url="start/glossary.html",
                               snippet=site.by_out["start/glossary.html"]["desc"], body="glossary terms abbreviations", top=True))
        for g in g_groups:
            for e in g["entries"]:
                search_idx.append(dict(
                    section="Glossary",
                    title=f"{e['term']} — {e['full']}" if e["full"] else e["term"],
                    url=f"start/glossary.html#{e['id']}",
                    snippet=e["first"],
                    body=f"{e['term']} {e['full']} {md_to_plain(e['def_md'])}"[:900],
                ))

    # Landing page
    write_page(out_dir, "index.html", render_page(
        site, "index.html", "Overview", build_landing(site, hero), [], splash=True))
    search_idx.append(dict(section=GROUP_START, title="Overview", url="index.html",
                           snippet="From hardware design code to a routed chip layout, with free tools and an AI agent.",
                           body="Auto-EDA overview choose your path look try use step by step proof Eyeriss cite", top=True))
    search_idx.append(dict(section=GROUP_EXAMPLES, title="Interactive chip viewer", url="viewer/index.html",
                           snippet="Zoom into the routed layouts layer by layer: starter NPU and MIT Eyeriss.",
                           body="viewer GDSII metal layers metal6 metal7 Rule 13 ruler macro die shot WebGL", top=True))

    # Primer
    if "start/primer.html" in site.by_out:
        md = read_src("docs/PRIMER.md")
        h, t = render_markdown(md, "docs", "start/primer.html")
        write_page(out_dir, "start/primer.html", render_page(
            site, "start/primer.html", "New to chip design?", h, t, edit_url=f"{GITHUB_EDIT}/docs/PRIMER.md"))
        add_search_entries(search_idx, GROUP_START, "start/primer.html", "New to chip design? (Primer)", md, top=True)

    # Quickstart (generated)
    qs = quickstart_md(site)
    h, t = render_markdown(qs, "", "start/quickstart.html")
    write_page(out_dir, "start/quickstart.html", render_page(
        site, "start/quickstart.html", "Quickstart", h, t,
        edit_url=f"{GITHUB_BLOB}/scripts/build_docs_site.py"))
    add_search_entries(search_idx, GROUP_START, "start/quickstart.html", "Quickstart", qs, top=True)

    # Examples
    npu_md = read_src("examples/tiny_systolic_npu/README.md")
    npu_out = "benchmarks/tiny-systolic-npu.html"
    h, t = render_markdown(npu_md, "examples/tiny_systolic_npu", npu_out)
    npu_fig = ""
    if "tiny_systolic_npu_die_labeled.png" not in npu_md:
        npu_fig = (
            '<figure class="doc-figure chip-frame">'
            '<img src="../assets/images/tiny_systolic_npu_die_labeled.png" width="1280" height="1698" loading="lazy" '
            'style="max-height:560px;width:auto" alt="Die shot of the starter NPU: four processing tiles between two rows of memory banks">'
            '<figcaption>tiny_systolic_npu &middot; 540 &times; 720 &micro;m at 45 nm &middot; 12 blocks &middot; 0 design-rule violations</figcaption></figure>'
        )
    h = inject_after_lead(h, '<div class="cta-row"><a class="btn btn-primary sm" href="../viewer/index.html?design=tiny_systolic_npu">'
                             'Open this layout in the chip viewer</a></div>' + npu_fig)
    write_page(out_dir, npu_out, render_page(
        site, npu_out, "Starter NPU", h, t, edit_url=f"{GITHUB_EDIT}/examples/tiny_systolic_npu/README.md"))
    add_search_entries(search_idx, GROUP_EXAMPLES, npu_out, "Starter NPU", npu_md, top=True)

    ey_out = "benchmarks/eyeriss-168pe.html"
    ey_readme = read_src("examples/eyeriss_168pe/README.md")
    ey_combined = ey_readme
    if src_exists("examples/eyeriss_168pe/SIGNOFF_CERTIFICATE.md"):
        ey_combined += "\n\n## Signoff certificate\n\n" + re.sub(
            r"^#\s+.*\n", "", read_src("examples/eyeriss_168pe/SIGNOFF_CERTIFICATE.md"))
    if src_exists("examples/eyeriss_168pe/ITERATION_LOG.md"):
        ey_combined += "\n\n## Autonomous convergence log\n\n" + re.sub(
            r"^#\s+.*\n", "", read_src("examples/eyeriss_168pe/ITERATION_LOG.md"))
    h, t = render_markdown(ey_combined, "examples/eyeriss_168pe", ey_out)
    h = inject_after_lead(h, '<div class="cta-row"><a class="btn btn-primary sm" href="../viewer/index.html?design=eyeriss_168pe">'
                             'Open this layout in the chip viewer</a></div>')
    write_page(out_dir, ey_out, render_page(
        site, ey_out, "MIT Eyeriss replication", h, t, edit_url=f"{GITHUB_EDIT}/examples/eyeriss_168pe/README.md"))
    add_search_entries(search_idx, GROUP_EXAMPLES, ey_out, "MIT Eyeriss replication", ey_combined, top=True)

    # Learn the flow
    for p in [p for p in site.pages if p["group"] == GROUP_LEARN]:
        md = read_src(p["src"])
        h, t = render_markdown(md, "docs", p["out"])
        if p["num"] == "03":
            filt = (
                '<div class="filter-bar"><label for="ruleFilterInput">Filter this table</label>'
                '<input id="ruleFilterInput" type="search" autocomplete="off" '
                'placeholder="Error code or keyword, e.g. PDN-0179, tapcell, GRT-0118">'
                '<span class="filter-count" id="ruleFilterCount" aria-live="polite"></span></div>'
            )
            # Attach the filter to the symptom table (the table under the "Symptom" heading).
            m_sym = re.search(r'<h2 id="symptom[^"]*"', h)
            start = m_sym.start() if m_sym else 0
            pos = h.find('<div class="table-scroll"', start)
            if pos == -1:
                pos = h.find('<div class="table-scroll"')
            if pos != -1:
                h = h[:pos] + filt + h[pos:]
        write_page(out_dir, p["out"], render_page(
            site, p["out"], page_title(p), h, t, edit_url=f"{GITHUB_EDIT}/{p['src']}"))
        add_search_entries(search_idx, GROUP_LEARN, p["out"], page_title(p), md, top=True)

    # Reference: skills
    sk_parts = [
        "<h1>Skills</h1>",
        '<aside class="summary" aria-label="Summary"><div class="summary-row"><div class="summary-k">In plain terms</div>'
        '<div class="summary-v"><p>A skill is a written procedure for one job, such as hardening a block or diagnosing '
        'congestion. The agent loads the matching skill and follows it step by step; a person can follow the same page '
        'as a checklist.</p></div></div><div class="summary-row"><div class="summary-k">Read this if</div>'
        '<div class="summary-v"><p>you want to know exactly what the agent will do at a given stage, or you are writing '
        'a new skill.</p></div></div></aside><!--/summary-->',
    ]
    sk_toc: List[Tuple[int, str, str]] = []
    for sk in SKILL_ORDER:
        path = f"skills/{sk}/SKILL.md"
        if not src_exists(path):
            continue
        meta, body = strip_frontmatter(read_src(path))
        body = re.sub(r"^#\s+.*\n+", "", body)
        sec_id = f"skill-{sk}"
        sk_toc.append((2, sec_id, sk))
        sub_html, _ = render_markdown(body.replace("\n## ", "\n### "), f"skills/{sk}", "reference/skills.html", id_prefix=f"{sk}-")
        desc = meta.get("description", "")
        sk_parts.append(
            f'<h2 id="{sec_id}"><code>{html.escape(sk)}</code>'
            f'<a class="hdr-anchor" href="#{sec_id}" aria-label="Link to this section">#</a></h2>'
            f'<p class="page-meta" style="margin-bottom:12px"><a href="{GITHUB_BLOB}/{path}" target="_blank" rel="noopener">View source</a></p>'
            + (f"<p><strong>{html.escape(desc)}</strong></p>" if desc else "")
            + sub_html
        )
        add_search_entries(search_idx, "Skill", f"reference/skills.html#{sec_id}", f"Skill: {sk}", body, id_prefix=f"{sk}-")
    write_page(out_dir, "reference/skills.html", render_page(
        site, "reference/skills.html", "Skills", "\n".join(sk_parts), sk_toc, edit_url=f"{GITHUB_TREE}/skills"))
    search_idx.append(dict(section=GROUP_REF, title="Skills", url="reference/skills.html",
                           snippet=site.by_out["reference/skills.html"]["desc"], body=" ".join(SKILL_ORDER), top=True))

    # Reference: agents
    ag_parts = [
        "<h1>Agents</h1>",
        '<aside class="summary" aria-label="Summary"><div class="summary-row"><div class="summary-k">In plain terms</div>'
        '<div class="summary-v"><p>One orchestrator owns the plan and the five review gates. It hands bounded jobs to '
        'specialists (RTL, place and route, congestion, area, baselines, figures) and collects structured results.'
        '</p></div></div></aside><!--/summary-->',
    ]
    ag_toc: List[Tuple[int, str, str]] = []
    for ag in AGENT_ORDER:
        path = f"agents/{ag}.md"
        if not src_exists(path):
            continue
        meta, body = strip_frontmatter(read_src(path))
        body = re.sub(r"^#\s+.*\n+", "", body)
        sec_id = f"agent-{ag}"
        ag_toc.append((2, sec_id, ag))
        sub_html, _ = render_markdown(body.replace("\n## ", "\n### "), "agents", "reference/agents.html", id_prefix=f"{ag}-")
        desc = meta.get("description", "")
        ag_parts.append(
            f'<h2 id="{sec_id}"><code>{html.escape(ag)}</code>'
            f'<a class="hdr-anchor" href="#{sec_id}" aria-label="Link to this section">#</a></h2>'
            f'<p class="page-meta" style="margin-bottom:12px"><a href="{GITHUB_BLOB}/{path}" target="_blank" rel="noopener">View source</a></p>'
            + (f"<p><strong>{html.escape(desc)}</strong></p>" if desc else "")
            + sub_html
        )
        add_search_entries(search_idx, "Agent", f"reference/agents.html#{sec_id}", f"Agent: {ag}", body, id_prefix=f"{ag}-")
    write_page(out_dir, "reference/agents.html", render_page(
        site, "reference/agents.html", "Agents", "\n".join(ag_parts), ag_toc, edit_url=f"{GITHUB_TREE}/agents"))
    search_idx.append(dict(section=GROUP_REF, title="Agents", url="reference/agents.html",
                           snippet=site.by_out["reference/agents.html"]["desc"], body=" ".join(AGENT_ORDER), top=True))

    # Reference: tools, MCP, GitHub Action
    agents_md = read_src("AGENTS.md") if src_exists("AGENTS.md") else "# Tools, MCP and GitHub Action\n"
    tools_extra_md = """

## MCP server (`scripts/auto_eda_mcp.py`)

Any Model Context Protocol client (Claude Code, Claude Desktop, Cursor, Codex CLI, Gemini CLI, Antigravity) can call Auto-EDA's helper scripts as structured JSON-RPC tools. The server is a single Python file with no pip dependencies:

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

Check it locally at any time:

```bash
python3 scripts/auto_eda_mcp.py --self-test
```

## GitHub Action: die shot

Render a multi-layer die figure and its disclosure caption from a routed GDS in any OpenROAD, OpenLane, LibreLane or TinyTapeout pull request. Supported PDKs: `nangate45`, `asap7`, `sky130`, `gf180`, `ihp-sg13g2`.

```yaml
- name: Render GDSII die shot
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
    tools_md = agents_md + tools_extra_md
    h, t = render_markdown(tools_md, "", "reference/tools-and-mcp.html")
    write_page(out_dir, "reference/tools-and-mcp.html", render_page(
        site, "reference/tools-and-mcp.html", "Tools, MCP and GitHub Action", h, t, edit_url=f"{GITHUB_EDIT}/AGENTS.md"))
    add_search_entries(search_idx, GROUP_REF, "reference/tools-and-mcp.html", "Tools, MCP and GitHub Action", tools_md, top=True)

    # Reference: related work
    md = read_src(RELATED_WORK[0])
    h, t = render_markdown(md, "docs", RELATED_WORK[1])
    write_page(out_dir, RELATED_WORK[1], render_page(
        site, RELATED_WORK[1], RELATED_WORK[2], h, t, edit_url=f"{GITHUB_EDIT}/{RELATED_WORK[0]}"))
    add_search_entries(search_idx, GROUP_REF, RELATED_WORK[1], RELATED_WORK[2], md, top=True)

    write_page(out_dir, "assets/search_index.json", json.dumps(search_idx, ensure_ascii=False, separators=(",", ":")))
    n_gloss = len({e["id"] for e in site.gloss_entries})
    print(f"Built Auto-EDA documentation site -> {out_dir} ({len(search_idx)} search entries, "
          f"{len(site.pages)} nav pages, {n_gloss} auto-linked glossary terms)")


def verify_site(out_dir: str) -> None:
    """Assert zero broken relative links/assets, no root-relative URLs, no CNAME, no external assets."""
    assert os.path.isfile(os.path.join(out_dir, ".nojekyll")), "Missing .nojekyll"
    assert not os.path.exists(os.path.join(out_dir, "CNAME")), "CNAME must not exist on Project Pages"
    html_files: List[str] = []
    for r, _dirs, files in os.walk(out_dir):
        for f in files:
            if f.endswith(".html"):
                html_files.append(os.path.join(r, f))
    assert len(html_files) >= 14, f"Expected >= 14 HTML pages, got {len(html_files)}"

    attr_pat = re.compile(r'(?:href|src)="([^"]+)"')
    ext_asset = re.compile(r'<(?:script|link|img|iframe)\b[^>]*\b(?:src|href)="(?:https?:)?//', re.I)
    css_ext = re.compile(r"@import|url\(\s*['\"]?(?:https?:)?//", re.I)
    errors: List[str] = []
    for hp in html_files:
        with open(hp, "r", encoding="utf-8") as f:
            txt = f.read()
        rel_hp = os.path.relpath(hp, out_dir)
        if ext_asset.search(txt):
            errors.append(f"{rel_hp}: external script/style/image/frame (no CDNs or trackers allowed)")
        for m in attr_pat.finditer(txt):
            url = html.unescape(m.group(1))
            if url.startswith(("http://", "https://", "mailto:", "#", "data:")):
                continue
            if url.startswith("/"):
                errors.append(f"{rel_hp}: root-relative URL '{url}' breaks the /Auto-EDA/ subpath")
                continue
            clean = url.split("#", 1)[0].split("?", 1)[0]
            if not clean:
                continue
            target = os.path.normpath(os.path.join(os.path.dirname(hp), clean))
            if os.path.isdir(target):
                target = os.path.join(target, "index.html")
            if not os.path.isfile(target):
                errors.append(f"{rel_hp}: broken relative target '{url}' -> {target}")
    with open(os.path.join(out_dir, "assets", "site.css"), "r", encoding="utf-8") as f:
        if css_ext.search(f.read()):
            errors.append("assets/site.css: external @import or url() (system fonts only)")

    with open(os.path.join(out_dir, "index.html"), "r", encoding="utf-8") as f:
        idx = f.read()
    for band in ('class="band hero', 'id="choose-your-path"', 'id="step-by-step"', 'id="proof"', 'id="cite"',
                 'id="closing-title"'):
        if band not in idx:
            errors.append(f"index.html: landing band missing ({band})")
    if "Built with Claude Code and Antigravity." not in idx:
        errors.append("index.html: footer acknowledgment missing")
    if os.path.isfile(os.path.join(REPO_ROOT, "docs", "GLOSSARY.md")):
        if not os.path.isfile(os.path.join(out_dir, "start", "glossary.html")):
            errors.append("start/glossary.html missing although docs/GLOSSARY.md exists")
        elif not any('class="gloss"' in open(p, encoding="utf-8").read() for p in html_files):
            errors.append("no glossary tooltips were rendered on any page")
    try:
        with open(os.path.join(out_dir, "assets", "search_index.json"), "r", encoding="utf-8") as f:
            json.load(f)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"assets/search_index.json unreadable: {exc}")

    if errors:
        for e in errors[:30]:
            print("VERIFY ERROR:", e, file=sys.stderr)
        raise SystemExit(f"FATAL: {len(errors)} site verification error(s)")
    # Soft check: in-site #anchors that do not exist (content may link to renamed headings).
    missing = 0
    for hp in html_files:
        with open(hp, "r", encoding="utf-8") as f:
            txt = f.read()
        for m in re.finditer(r'href="([^"#:]*)#([^"]+)"', txt):
            tgt = os.path.normpath(os.path.join(os.path.dirname(hp), m.group(1))) if m.group(1) else hp
            if os.path.isdir(tgt):
                tgt = os.path.join(tgt, "index.html")
            if not os.path.isfile(tgt) or tgt.endswith(os.path.join("viewer", "index.html")):
                continue
            with open(tgt, "r", encoding="utf-8") as f2:
                if f'id="{html.unescape(m.group(2))}"' not in f2.read():
                    missing += 1
                    if missing <= 10:
                        print(f"VERIFY WARN: {os.path.relpath(hp, out_dir)}: anchor '#{m.group(2)}' not found in "
                              f"{os.path.relpath(tgt, out_dir)}", file=sys.stderr)
    print(f"Site verification PASS: {len(html_files)} HTML pages, 0 broken relative links, 0 root-path leaks, "
          "no external assets, no CNAME.")


def main() -> int:
    ap = argparse.ArgumentParser(description="Build the static Auto-EDA documentation website.")
    ap.add_argument("--out", default=os.path.join(REPO_ROOT, "site"), help="Output directory (default: site/)")
    ap.add_argument("--verify", action="store_true", help="Verify internal links, assets, and subpath safety")
    a = ap.parse_args()
    out_abs = os.path.abspath(a.out)
    build_site(out_abs)
    if a.verify:
        verify_site(out_abs)
    return 0


if __name__ == "__main__":
    sys.exit(main())
