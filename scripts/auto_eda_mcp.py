#!/usr/bin/env python3
"""auto_eda_mcp.py — zero-dependency stdio MCP server wrapping Auto-EDA scripts.

Exposes Auto-EDA's deterministic inspection, planning, signoff, and rendering
tools over the Model Context Protocol (JSON-RPC 2.0 stdio) so any MCP-capable
coding harness (Claude Code, Claude Desktop, Cursor, Codex CLI, Gemini CLI,
Antigravity) can invoke them natively without external pip packages.

Run as MCP server (stdio):
    python3 scripts/auto_eda_mcp.py

Verify protocol & tool dispatch locally:
    python3 scripts/auto_eda_mcp.py --self-test
"""
import json
import os
import subprocess
import sys
from typing import Any, Dict, List, Optional

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROTOCOL_VERSION = "2024-11-05"

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "orfs_digest",
        "description": "Summarize an ORFS workdir (METRICS2.1 stage JSONs, area, timing, power, and TritonRoute per-iteration DRC curve) in ~40 lines instead of reading raw logs.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "workdir": {"type": "string", "description": "Path to ORFS workdir"},
                "variant": {"type": "string", "description": "FLOW_VARIANT (default: base)"},
            },
            "required": ["workdir"],
        },
    },
    {
        "name": "drc_spatial_digest",
        "description": "Cluster 5_route_drc.rpt or congestion.rpt markers against placed macro boundaries (MACRO_EDGE, MACRO_INTERIOR, DIE_BOUNDARY, CHANNEL_TILE) and optionally render a 2D PNG hotspot map.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Path to ORFS workdir or .rpt file"},
                "die": {"type": "string", "description": "Optional die size WxH in um"},
                "heatmap_png": {"type": "string", "description": "Optional output PNG path for 2D hotspot overlay"},
            },
            "required": ["target"],
        },
    },
    {
        "name": "sta_to_rtl",
        "description": "Decompose OpenSTA setup/hold paths, map cells to Yosys RTL file:line attributes, and classify fixes (MACRO_INTERNAL_ARC, WIRE_DOMINATED, SYNTH_TUNABLE, LOGIC_DEPTH_WALL, HOLD_VIOLATION).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Path to ORFS workdir or OpenSTA .rpt"},
                "clock_period_ns": {"type": "number", "description": "Optional target clock period in ns"},
                "top_k": {"type": "integer", "description": "Max paths per group (default: 5)"},
            },
            "required": ["target"],
        },
    },
    {
        "name": "verify_obs_treaty",
        "description": "Gate G1 check: assert a hardened block abstract (.lef) obstructs only <= max_metal so top-level PDN straps on upper metals stay clear.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "lef_path": {"type": "string"},
                "block_name": {"type": "string"},
                "max_metal": {"type": "integer"},
                "array_coverage": {"type": "number", "description": "Optional fraction (0..1) of chip area tiled by this block (Rule 13)"},
            },
            "required": ["lef_path", "block_name", "max_metal"],
        },
    },
    {
        "name": "plan_srams",
        "description": "Evaluate SRAM macro banking and halo-aware consolidation on NanGate45 fakeram45 (or custom LEFs), optionally emitting behavioral/blackbox Verilog wrappers and binary GDSII stubs.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "stores": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of store specs: NAME:DEPTHxWIDTH[:banks=N]",
                },
                "halo_um": {"type": "number"},
                "gap_um": {"type": "number"},
                "emit_verilog": {"type": "string"},
                "emit_gds_dir": {"type": "string"},
            },
            "required": ["stores"],
        },
    },
    {
        "name": "branch_from_odb",
        "description": "Fork an ORFS workdir from a completed stage checkpoint (synth, floorplan, place, cts, grt) via mtime-preserving hardlinks so make skips upstream stages.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "src_workdir": {"type": "string"},
                "dst_workdir": {"type": "string"},
                "stage": {"type": "string", "enum": ["synth", "floorplan", "place", "cts", "grt"]},
            },
            "required": ["src_workdir", "dst_workdir", "stage"],
        },
    },
    {
        "name": "verify_signoff",
        "description": "Out-of-band Gate G1-G4 and Honesty Doctrine auditor: checks monotonic timestamps, SDC clock preservation, macro/stdcell preservation, 0 DRC, and emits a SHA-256 certificate.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "design_dir": {"type": "string"},
                "work_dir": {"type": "string"},
                "expected_clock_ns": {"type": "number"},
                "expected_macros": {"type": "integer"},
                "cert_out": {"type": "string"},
            },
            "required": ["design_dir", "work_dir"],
        },
    },
    {
        "name": "area_report",
        "description": "Extract measured area/PPA from an ORFS workdir and optionally emit an IEEE/ACM booktabs LaTeX comparison table separating measured and scaled rows.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "workdir": {"type": "string"},
                "memory_kb": {"type": "number"},
                "unit_name": {"type": "string"},
                "unit_count": {"type": "integer"},
                "scale_to": {"type": "string", "description": "Optional 'NODE:DIV_FACTOR[:CITE_KEY]'"},
                "emit_latex": {"type": "string"},
            },
            "required": ["workdir"],
        },
    },
    {
        "name": "postmortem_distill",
        "description": "Diff a failed ORFS design/workdir against a clean 0-DRC design/workdir to draft a new symptom -> root cause -> fix row for docs/03_HARD_RULES.md.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "failed_design": {"type": "string"},
                "failed_work": {"type": "string"},
                "clean_design": {"type": "string"},
                "clean_work": {"type": "string"},
            },
            "required": ["failed_design", "failed_work", "clean_design", "clean_work"],
        },
    },
    {
        "name": "render_die_shot",
        "description": "Render a photorealistic die shot + mandatory honesty disclosure caption from a routed GDSII file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "gds": {"type": "string"},
                "output": {"type": "string"},
                "sif": {"type": "string"},
                "die_um": {"type": "string"},
                "pdk": {"type": "string", "enum": ["nangate45", "asap7", "sky130", "gf180", "ihp-sg13g2"]},
                "palette": {"type": "string", "enum": ["nv-dark", "gold", "blueprint"]},
                "density_fill": {"type": "boolean"},
                "seal_ring": {"type": "boolean"},
                "labels": {"type": "string"},
            },
            "required": ["gds", "output"],
        },
    },
]


def invoke_script(script_name: str, args: List[str]) -> Dict[str, Any]:
    cmd = [sys.executable, os.path.join(SCRIPT_DIR, script_name)] + args
    res = subprocess.run(cmd, capture_output=True, text=True)
    text = (res.stdout + ("\n" + res.stderr if res.stderr else "")).strip()
    return {
        "content": [{"type": "text", "text": text or f"(exit code {res.returncode})"}],
        "isError": res.returncode != 0,
    }


def dispatch_tool(name: str, a: Dict[str, Any]) -> Dict[str, Any]:
    if name == "orfs_digest":
        cli = [a["workdir"], "--json"]
        if a.get("variant"):
            cli += ["--variant", str(a["variant"])]
        return invoke_script("orfs_digest.py", cli)

    if name == "drc_spatial_digest":
        cli = [a["target"], "--json"]
        if a.get("die"):
            cli += ["--die", str(a["die"])]
        if a.get("heatmap_png"):
            cli += ["--heatmap-png", str(a["heatmap_png"])]
        return invoke_script("drc_spatial_digest.py", cli)

    if name == "sta_to_rtl":
        cli = [a["target"], "--json"]
        if a.get("clock_period_ns") is not None:
            cli += ["--clock-period-ns", str(a["clock_period_ns"])]
        if a.get("top_k") is not None:
            cli += ["--top-k", str(a["top_k"])]
        return invoke_script("sta_to_rtl.py", cli)

    if name == "verify_obs_treaty":
        cli = [a["lef_path"], a["block_name"], str(a["max_metal"])]
        if a.get("array_coverage") is not None:
            cli += ["--array-coverage", str(a["array_coverage"])]
        return invoke_script("verify_obs_treaty.py", cli)

    if name == "plan_srams":
        cli = ["--json"]
        for s in a["stores"]:
            cli += ["--store", str(s)]
        if a.get("halo_um") is not None:
            cli += ["--halo-um", str(a["halo_um"])]
        if a.get("gap_um") is not None:
            cli += ["--gap-um", str(a["gap_um"])]
        if a.get("emit_verilog"):
            cli += ["--emit-verilog", str(a["emit_verilog"])]
        if a.get("emit_gds_dir"):
            cli += ["--emit-gds-dir", str(a["emit_gds_dir"])]
        return invoke_script("plan_srams.py", cli)

    if name == "branch_from_odb":
        return invoke_script("branch_from_odb.py", [a["src_workdir"], a["dst_workdir"], "--stage", a["stage"]])

    if name == "verify_signoff":
        cli = [a["design_dir"], a["work_dir"]]
        if a.get("expected_clock_ns") is not None:
            cli += ["--expected-clock-ns", str(a["expected_clock_ns"])]
        if a.get("expected_macros") is not None:
            cli += ["--expected-macros", str(a["expected_macros"])]
        if a.get("cert_out"):
            cli += ["--cert-out", str(a["cert_out"])]
        return invoke_script("verify_signoff.py", cli)

    if name == "area_report":
        cli = ["--workdir", a["workdir"], "--json"]
        if a.get("memory_kb") is not None:
            cli += ["--memory-kb", str(a["memory_kb"])]
        if a.get("unit_name"):
            cli += ["--unit-name", str(a["unit_name"])]
        if a.get("unit_count") is not None:
            cli += ["--unit-count", str(a["unit_count"])]
        if a.get("scale_to"):
            cli += ["--scale-to", str(a["scale_to"])]
        if a.get("emit_latex"):
            cli += ["--emit-latex", str(a["emit_latex"])]
        return invoke_script("area_report.py", cli)

    if name == "postmortem_distill":
        return invoke_script(
            "postmortem_distill.py",
            [a["failed_design"], a["failed_work"], a["clean_design"], a["clean_work"]],
        )

    if name == "render_die_shot":
        cli = [a["gds"], "-o", a["output"]]
        if a.get("sif"):
            cli += ["--sif", str(a["sif"])]
        if a.get("die_um"):
            cli += ["--die-um", str(a["die_um"])]
        if a.get("pdk"):
            cli += ["--pdk", str(a["pdk"])]
        if a.get("palette"):
            cli += ["--palette", str(a["palette"])]
        if a.get("density_fill"):
            cli.append("--density-fill")
        if a.get("seal_ring"):
            cli.append("--seal-ring")
        if a.get("labels"):
            cli += ["--labels", str(a["labels"])]
        return invoke_script("render_die_shot.py", cli)

    return {"content": [{"type": "text", "text": f"Unknown tool: {name}"}], "isError": True}


def handle_rpc(msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    method = msg.get("method", "")
    req_id = msg.get("id")

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "auto-eda-mcp", "version": "0.2.0"},
            },
        }
    if method.startswith("notifications/"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = msg.get("params") or {}
        res = dispatch_tool(params.get("name", ""), params.get("arguments") or {})
        return {"jsonrpc": "2.0", "id": req_id, "result": res}

    if req_id is not None:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
    return None


def serve_stdio() -> int:
    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer
    while True:
        line = stdin.readline()
        if not line:
            break
        stripped = line.strip()
        if not stripped:
            continue
        use_headers = False
        if stripped.lower().startswith(b"content-length:"):
            use_headers = True
            length = int(stripped.split(b":", 1)[1].strip())
            while True:
                hdr = stdin.readline()
                if not hdr or hdr in (b"\r\n", b"\n"):
                    break
            body = stdin.read(length)
        else:
            body = stripped

        try:
            msg = json.loads(body.decode("utf-8"))
        except Exception as exc:
            err = json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}).encode("utf-8")
            stdout.write(err + b"\n")
            stdout.flush()
            continue

        resp = handle_rpc(msg)
        if resp is not None:
            raw = json.dumps(resp).encode("utf-8")
            if use_headers:
                stdout.write(f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii") + raw)
            else:
                stdout.write(raw + b"\n")
            stdout.flush()
    return 0


def run_self_test() -> int:
    r1 = handle_rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert r1 and r1["result"]["serverInfo"]["name"] == "auto-eda-mcp"
    r2 = handle_rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert r2 and len(r2["result"]["tools"]) == 10
    r3 = handle_rpc({
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {"name": "plan_srams", "arguments": {"stores": ["buf:256x32:banks=4"]}},
    })
    assert r3 and not r3["result"]["isError"]
    parsed = json.loads(r3["result"]["content"][0]["text"])
    assert parsed["stores"][0]["store"] == "buf"
    print(f"MCP self-test PASS: {len(r2['result']['tools'])} tools verified.")
    return 0


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(run_self_test())
    sys.exit(serve_stdio())
