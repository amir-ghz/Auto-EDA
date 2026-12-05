#!/usr/bin/env python3
"""plan_srams.py — SRAM macro selection, halo-aware bank consolidation, and stub generator.

On memory-heavy accelerators, 80-95% of die area and most global-route congestion
are set by SRAM macro selection and banking. Over-banking into dozens of tiny macros
inflates total area via per-macro halos + PDN keepouts and explodes mux fanout nets.

This script:
  1. Evaluates logical SRAM stores (depth x width x banks) against available open
     macros (all 22 NanGate45 fakeram45 macros built in, plus optional --lef-dir).
  2. Ranks candidate macro mappings by effective silicon footprint INCLUDING
     MACRO_PLACE_HALO and inter-macro routing gap, surfacing bank-consolidation wins.
  3. Optionally emits:
       --emit-verilog <out.v>  : behavioral + synthesis blackbox wrapper modules
                                 using the exact fakeram45 pinout (clk, ce_in, we_in,
                                 addr_in, wd_in, w_mask_in, rd_out)
       --emit-gds-dir <dir>    : valid binary GDSII outline stub files (<macro>.gds)
                                 so ORFS `make gds` (ADDITIONAL_GDS) merges cleanly
                                 without requiring external GDS stub generators.

Usage:
    plan_srams.py --store scratchpad:4096x64:banks=8 [--store weight_buf:1024x128]
                  [--halo-um 8] [--gap-um 20] [--emit-verilog wrappers.v]
                  [--emit-gds-dir blocks/] [--json]
"""
import argparse
import glob
import json
import math
import os
import re
import struct
import sys
from typing import Any, Dict, List, Optional, Tuple

# Exact (depth, width) -> (macro_name, width_um, height_um) from ORFS 26Q2 NanGate45 LEFs
NANGATE45_FAKERAMS: List[Tuple[str, int, int, float, float]] = [
    ("fakeram45_32x32",    32,   32,  19.57,  40.60),
    ("fakeram45_32x64",    32,   64,  36.86,  62.00),
    ("fakeram45_64x7",     64,    7,  10.64,  36.40),
    ("fakeram45_64x15",    64,   15,  11.21,  58.80),
    ("fakeram45_64x21",    64,   21,  15.77,  60.20),
    ("fakeram45_64x32",    64,   32,  20.14,  61.60),
    ("fakeram45_64x62",    64,   62,  77.90,  60.50),
    ("fakeram45_64x64",    64,   64,  77.90,  62.20),
    ("fakeram45_64x96",    64,   96,  54.53,  89.40),
    ("fakeram45_64x124",   64,  124,  78.09, 112.60),
    ("fakeram45_128x32",  128,   32,  78.47,  42.00),
    ("fakeram45_128x116", 128,  116,  74.48, 124.60),
    ("fakeram45_128x256", 128,  256, 151.81, 223.90),
    ("fakeram45_256x16",  256,   16,  77.71,  40.60),
    ("fakeram45_256x32",  256,   32,  78.66,  64.40),
    ("fakeram45_256x34",  256,   34,  98.42,  65.80),
    ("fakeram45_256x48",  256,   48, 115.71,  67.20),
    ("fakeram45_256x95",  256,   95, 115.14, 119.00),
    ("fakeram45_256x96",  256,   96, 115.14, 119.00),
    ("fakeram45_512x64",  512,   64, 152.57, 113.40),
    ("fakeram45_1024x32", 1024,  32, 152.19, 107.80),
    ("fakeram45_2048x39", 2048,  39, 206.91, 219.80),
]


def load_catalog(lef_dir: Optional[str]) -> List[Tuple[str, int, int, float, float]]:
    if not lef_dir:
        return list(NANGATE45_FAKERAMS)
    cat: List[Tuple[str, int, int, float, float]] = []
    for p in sorted(glob.glob(os.path.join(lef_dir, "*.lef"))):
        txt = open(p, "r", encoding="utf-8", errors="replace").read()
        for m in re.finditer(r"MACRO\s+(\S+_(\d+)x(\d+)\S*).*?SIZE\s+([\d.]+)\s+BY\s+([\d.]+)", txt, re.S):
            cat.append((m.group(1), int(m.group(2)), int(m.group(3)), float(m.group(4)), float(m.group(5))))
    return cat or list(NANGATE45_FAKERAMS)


def parse_store_arg(spec: str) -> Dict[str, Any]:
    # Format: name:depthxwidth[:banks=N]
    parts = spec.split(":")
    if len(parts) < 2 or "x" not in parts[1].lower():
        sys.exit(f"FATAL: invalid --store '{spec}' (expected name:DEPTHxWIDTH[:banks=N])")
    name = parts[0]
    d_str, w_str = parts[1].lower().split("x", 1)
    banks = 1
    for extra in parts[2:]:
        if extra.startswith("banks="):
            banks = max(1, int(extra.split("=", 1)[1]))
    return {"name": name, "bank_depth": int(d_str), "bank_width": int(w_str), "banks": banks}


def evaluate_store(
    store: Dict[str, Any],
    catalog: List[Tuple[str, int, int, float, float]],
    halo_um: float,
    gap_um: float,
) -> Dict[str, Any]:
    bd, bw, nb = store["bank_depth"], store["bank_width"], store["banks"]
    total_bits = bd * bw * nb
    candidates = []

    for mname, md, mw, w_um, h_um in catalog:
        # Option A: keep requested logical bank count nb
        d_tiles = math.ceil(bd / md)
        w_tiles = math.ceil(bw / mw)
        n_macros = nb * d_tiles * w_tiles
        raw_area_mm2 = n_macros * (w_um * h_um) / 1e6
        eff_w = w_um + 2.0 * halo_um + gap_um
        eff_h = h_um + 2.0 * halo_um + gap_um
        eff_area_mm2 = n_macros * (eff_w * eff_h) / 1e6
        bit_eff = total_bits / max(1, n_macros * md * mw)
        candidates.append({
            "mode": f"keep_{nb}_banks",
            "macro": mname,
            "macro_wh_um": [w_um, h_um],
            "banks": nb,
            "tiles_per_bank": [d_tiles, w_tiles],
            "total_macros": n_macros,
            "raw_macro_mm2": round(raw_area_mm2, 4),
            "effective_pitched_mm2": round(eff_area_mm2, 4),
            "halo_gap_overhead_pct": round(100.0 * (eff_area_mm2 - raw_area_mm2) / max(raw_area_mm2, 1e-9), 1),
            "bit_packing_efficiency": round(bit_eff, 3),
        })

        # Option B: consolidated banking (if nb > 1 and a deeper/wider macro halves macro count)
        if nb >= 2 and md >= bd * 2 and (nb % 2 == 0):
            cons_banks = nb // (md // bd)
            if cons_banks >= 1 and (nb % cons_banks == 0):
                w_tiles_c = math.ceil(bw / mw)
                n_mac_c = cons_banks * w_tiles_c
                if n_mac_c < n_macros:
                    raw_c = n_mac_c * (w_um * h_um) / 1e6
                    eff_c = n_mac_c * (eff_w * eff_h) / 1e6
                    candidates.append({
                        "mode": f"consolidate_to_{cons_banks}_banks (time-mux or wider word)",
                        "macro": mname,
                        "macro_wh_um": [w_um, h_um],
                        "banks": cons_banks,
                        "tiles_per_bank": [1, w_tiles_c],
                        "total_macros": n_mac_c,
                        "raw_macro_mm2": round(raw_c, 4),
                        "effective_pitched_mm2": round(eff_c, 4),
                        "halo_gap_overhead_pct": round(100.0 * (eff_c - raw_c) / max(raw_c, 1e-9), 1),
                        "bit_packing_efficiency": round(total_bits / max(1, n_mac_c * md * mw), 3),
                    })

    # Prefer feasible macro counts (<=256 per store) and minimal effective pitched area
    candidates.sort(key=lambda c: (c["effective_pitched_mm2"] + 0.0005 * c["total_macros"], -c["bit_packing_efficiency"]))
    return {
        "store": store["name"],
        "logical_spec": f"{nb} banks x ({bd} x {bw}) = {total_bits // 8 / 1024:.2f} KB",
        "top_candidates": candidates[:5],
    }


def generate_verilog_models(macros_needed: List[Tuple[str, int, int]], out_v: str) -> None:
    blocks = [
        "// Auto-generated by Auto-EDA scripts/plan_srams.py",
        "// Pinout matches ORFS NanGate45 fakeram45 LEF/Liberty definitions.",
        "// Guarded by SYNTHESIS: behavioral array in iverilog, blackbox in Yosys.",
        "`timescale 1ns / 1ps",
        "",
    ]
    for mname, depth, width in macros_needed:
        abits = max(1, (depth - 1).bit_length())
        blocks.append(f"(* blackbox *)")
        blocks.append(f"module {mname} (")
        blocks.append(f"    input  wire             clk,")
        blocks.append(f"    input  wire             ce_in,")
        blocks.append(f"    input  wire             we_in,")
        blocks.append(f"    input  wire [{abits-1}:0]      addr_in,")
        blocks.append(f"    input  wire [{width-1}:0]     wd_in,")
        blocks.append(f"    input  wire [{width-1}:0]     w_mask_in,")
        blocks.append(f"    output reg  [{width-1}:0]     rd_out")
        blocks.append(");")
        blocks.append("`ifndef SYNTHESIS")
        blocks.append(f"    reg [{width-1}:0] mem [0:{depth-1}];")
        blocks.append("    always @(posedge clk) begin")
        blocks.append("        if (ce_in) begin")
        blocks.append("            if (we_in)")
        blocks.append("                mem[addr_in] <= (mem[addr_in] & ~w_mask_in) | (wd_in & w_mask_in);")
        blocks.append("            rd_out <= mem[addr_in];")
        blocks.append("        end")
        blocks.append("    end")
        blocks.append("`endif")
        blocks.append("endmodule\n")

    os.makedirs(os.path.dirname(os.path.abspath(out_v)), exist_ok=True)
    with open(out_v, "w", encoding="utf-8") as f:
        f.write("\n".join(blocks))


def _gds_rec(rtype: int, dtype: int, payload: bytes = b"") -> bytes:
    if len(payload) % 2 == 1:
        payload += b"\x00"
    return struct.pack(">HH", 4 + len(payload), (rtype << 8) | dtype) + payload


def _gds_real8(val: float) -> bytes:
    """Encode Python float into GDSII 8-byte excess-64 hexadecimal floating point."""
    if val == 0.0:
        return b"\x00" * 8
    sign = 0x80 if val < 0 else 0x00
    val = abs(val)
    exp16 = math.floor(math.log(val, 16)) + 1
    mant = val / (16.0 ** exp16)
    while mant >= 1.0:
        mant /= 16.0
        exp16 += 1
    while mant < 1.0 / 16.0:
        mant *= 16.0
        exp16 -= 1
    mant_int = int(round(mant * (1 << 56)))
    if mant_int >= (1 << 56):
        mant_int >>= 4
        exp16 += 1
    b0 = sign | ((exp16 + 64) & 0x7F)
    return bytes([b0]) + mant_int.to_bytes(7, "big")


def write_stub_gds(path: str, cell_name: str, w_um: float, h_um: float, gds_scale: float = 10.0) -> None:
    """Write a minimal spec-compliant GDSII outline cell (default 10x scale matching NanGate45 ORFS def2stream)."""
    ts = struct.pack(">12h", 2026, 1, 1, 0, 0, 0, 2026, 1, 1, 0, 0, 0)
    w_dbu = int(round(w_um * gds_scale * 1000.0))
    h_dbu = int(round(h_um * gds_scale * 1000.0))
    pts = struct.pack(">10i", 0, 0, w_dbu, 0, w_dbu, h_dbu, 0, h_dbu, 0, 0)

    stream = b"".join([
        _gds_rec(0x00, 0x02, struct.pack(">h", 600)),                       # HEADER v6.0
        _gds_rec(0x01, 0x02, ts),                                           # BGNLIB
        _gds_rec(0x02, 0x06, b"FAKERAM_STUB"),                              # LIBNAME
        _gds_rec(0x03, 0x05, _gds_real8(1e-3) + _gds_real8(1e-9)),          # UNITS (1nm dbu)
        _gds_rec(0x05, 0x02, ts),                                           # BGNSTR
        _gds_rec(0x06, 0x06, cell_name.encode("ascii")),                    # STRNAME
        _gds_rec(0x08, 0x00),                                               # BOUNDARY (PR boundary / m1 ring)
        _gds_rec(0x0D, 0x02, struct.pack(">h", 235)),                       # LAYER 235 (PR boundary)
        _gds_rec(0x0E, 0x02, struct.pack(">h", 0)),                         # DATATYPE 0
        _gds_rec(0x10, 0x03, pts),                                          # XY
        _gds_rec(0x11, 0x00),                                               # ENDEL
        _gds_rec(0x07, 0x00),                                               # ENDSTR
        _gds_rec(0x04, 0x00),                                               # ENDLIB
    ])
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as f:
        f.write(stream)


def main() -> int:
    ap = argparse.ArgumentParser(description="Plan SRAM macro banking, consolidation, wrappers, and GDS stubs.")
    ap.add_argument("--store", action="append", default=[], help="Logical store: NAME:DEPTHxWIDTH[:banks=N]")
    ap.add_argument("--lef-dir", default=None, help="Optional directory of SRAM macro LEF files")
    ap.add_argument("--halo-um", type=float, default=8.0, help="MACRO_PLACE_HALO in um (default: 8.0)")
    ap.add_argument("--gap-um", type=float, default=20.0, help="Inter-macro routing channel allowance in um (default: 20.0)")
    ap.add_argument("--emit-verilog", default=None, help="Write behavioral + blackbox Verilog models for top chosen macros")
    ap.add_argument("--emit-gds-dir", default=None, help="Write binary GDSII stub files (<macro>.gds) for top chosen macros")
    ap.add_argument("--gds-scale", type=float, default=10.0, help="GDS coordinate multiplier for stubs (default: 10.0 for NanGate45 ORFS)")
    ap.add_argument("--json", action="store_true", help="Emit JSON output")
    args = ap.parse_args()

    if not args.store:
        ap.error("provide at least one --store NAME:DEPTHxWIDTH[:banks=N]")

    catalog = load_catalog(args.lef_dir)
    cat_by_name = {c[0]: c for c in catalog}
    results = [evaluate_store(parse_store_arg(s), catalog, args.halo_um, args.gap_um) for s in args.store]

    chosen_macros: Dict[str, Tuple[str, int, int, float, float]] = {}
    for r in results:
        for cand in r["top_candidates"][:2]:
            m = cand["macro"]
            if m in cat_by_name:
                chosen_macros[m] = cat_by_name[m]

    if args.emit_verilog:
        generate_verilog_models([(v[0], v[1], v[2]) for v in chosen_macros.values()], args.emit_verilog)
    if args.emit_gds_dir:
        for v in chosen_macros.values():
            write_stub_gds(os.path.join(args.emit_gds_dir, f"{v[0]}.gds"), v[0], v[3], v[4], args.gds_scale)

    payload = {
        "halo_um": args.halo_um,
        "gap_um": args.gap_um,
        "stores": results,
        "emitted_verilog": os.path.abspath(args.emit_verilog) if args.emit_verilog else None,
        "emitted_gds_dir": os.path.abspath(args.emit_gds_dir) if args.emit_gds_dir else None,
    }

    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    print(f"=== SRAM Banking & Consolidation Plan (halo={args.halo_um} um, gap={args.gap_um} um) ===")
    for r in results:
        print(f"\nStore '{r['store']}': {r['logical_spec']}")
        for idx, c in enumerate(r["top_candidates"], 1):
            print(
                f"  {idx}. {c['macro']:18} [{c['mode']}] -> {c['total_macros']:3d} macros | "
                f"raw={c['raw_macro_mm2']:.4f} mm2, pitched={c['effective_pitched_mm2']:.4f} mm2 "
                f"(+{c['halo_gap_overhead_pct']}% halo/gap), bit_eff={c['bit_packing_efficiency']:.2f}"
            )
    if payload["emitted_verilog"]:
        print(f"\nVerilog models : {payload['emitted_verilog']}")
    if payload["emitted_gds_dir"]:
        print(f"GDSII stubs    : {payload['emitted_gds_dir']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
