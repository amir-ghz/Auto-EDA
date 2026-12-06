#!/usr/bin/env python3
"""gen_macro_placement.py — config-driven packed macro-placement generator for Auto-EDA.

For hierarchical chip assembly: it reads an ORFS synthesized netlist for the EXACT macro
instance names, maps each to a geometric slot via a
JSON floorplan spec, and emits `place_macro` commands. It preserves the mechanics that keep
long P&R runs from failing three hours in (Auto-EDA hard rules 1/4/6/8, chip-assemble Gate G2):

  * parse macro sizes from the block LEFs (SIZE ... BY ...),
  * extract generate-loop indices from escaped instance names (\\ROW[0].COL[3].u_tile),
  * ASSERT the count of every macro region (catch a rename/count bug now),
  * ESCAPE odb bracket names (ROW\\[0\\].u_row.BANK\\[0\\].u) — unescaped -> MPL-0020,
  * PACK bands and float the top band FLUSH to the die top so the freed height becomes one
    full-width routing escape channel (relieves center congestion — hard rule 4),
  * PRINT the required die size and ASSERT it fits DIE before you launch.

The floorplan is DATA, not code: bands stacked vertically, each band a set of macro-grid
regions. See examples/example_floorplan.json for a worked example spec, and
docs/02_FLOW.md (stage 3) + the chip-assemble skill for the doctrine.

Usage:
    gen_macro_placement.py <floorplan.json> <synth.v> <out.tcl> \\
        [--lef name=path.lef ...] [--die WxH]

    --lef binds a macro name declared in the spec to a LEF file (for SIZE lookup); macros
          given an explicit "size" in the spec don't need a --lef.
    --die overrides the spec's die.w/die.h (handy for a pnr-sweep bracket).

Region layouts:
  index_grid   x=col*px, y=row*py  from row_key/col_key indices in the instance name.
  linear_grid  sort by sort_key, then row=k//cols, col=k%cols.
  single       one macro; position from x0/x_after and y_rows/y_pad within the band.
Region x-origin: "x0" (absolute, default = margin) or "x_after":<prior region> (+gap).
Bands: listed bottom-to-top; anchor "bottom" stacks upward, anchor "top" floats flush to the
die top (the freed height below becomes the routing escape channel).
Optional per-region: "orient" (default R0), "select" (substring), "count" (assert),
"slice":[start,end], "sort_key", "spread_x":true (auto px across die width).

See the module docstring's example, or examples/example_floorplan.json, for the full schema.
"""
import argparse
import json
import re
import sys


# ---------------------------------------------------------------- low-level helpers
def lef_size(path, macro):
    txt = open(path).read()
    m = re.search(rf"MACRO {re.escape(macro)}.*?SIZE\s+([\d.]+)\s+BY\s+([\d.]+)", txt, re.S)
    if not m:
        sys.exit(f"FATAL: SIZE of macro '{macro}' not found in {path}")
    return float(m.group(1)), float(m.group(2))


def idx(name, *keys):
    """Extract integer indices for the given generate-label keys, in order (None if absent)."""
    out = []
    for k in keys:
        m = re.search(rf"{re.escape(k)}\[(\d+)\]", name)
        out.append(int(m.group(1)) if m else None)
    return out


def esc(name):
    """odb instance escaping: strip the Verilog leading backslash, escape [ ] (hard rule 6)."""
    return name.lstrip("\\").replace("[", "\\[").replace("]", "\\]")


def find_instances(src, cell):
    """All instance names of a given cell type in the flattened netlist (escaped names)."""
    return re.findall(rf"{re.escape(cell)}\s+(\\?\S+)\s*\(", src)


# ---------------------------------------------------------------- the generator
class Floorplanner:
    def __init__(self, spec, src, sizes, die):
        self.spec, self.src, self.size = spec, src, sizes
        self.DW, self.DH = die["w"], die["h"]
        default_margin = float(die.get("margin", 80.0))
        self.MARGIN_X = float(die.get("margin_x", default_margin))
        self.MARGIN_Y = float(die.get("margin_y", default_margin))
        self.MARGIN = self.MARGIN_Y
        self.GAP = float(die.get("gap", 60.0))
        self.insts = {name: find_instances(src, name) for name in spec["macros"]}
        for name, m in spec["macros"].items():                 # assert per-cell totals
            if "count" in m:
                got = len(self.insts[name])
                assert got == m["count"], f"expected {m['count']} {name}, got {got}"
        self.xmax = {}   # region name -> right x-extent (enables "x_after")
        self.grid_gaps_x = []
        self.grid_gaps_y = []

    def _select(self, region):
        names = list(self.insts[region["cell"]])
        if "select" in region:
            names = [n for n in names if region["select"] in n]
        if "count" in region:
            assert len(names) == region["count"], \
                f"region {region['name']}: expected {region['count']}, got {len(names)}"
        if "sort_key" in region:
            sk = region["sort_key"]
            names.sort(key=lambda n: (idx(n, sk)[0] if idx(n, sk)[0] is not None else 0))
        if "slice" in region:
            names = names[region["slice"][0]:region["slice"][1]]
        return names

    def _x0(self, region):
        if "x_after" in region:
            return self.xmax[region["x_after"]] + self.GAP
        return float(region.get("x0", self.MARGIN_X))

    def place_region(self, region, base_y):
        """Return (placements, region_top) at vertical base_y. Pure geometry — no emission.
        Each placement is (name, x, y, orient, mw, mh) so the die-fit math needs no reverse map."""
        names = self._select(region)
        mw, mh = self.size[region["cell"]]
        x0, orient, lay = self._x0(region), region.get("orient", "R0"), region["layout"]
        placements, rx_max, top = [], x0, base_y

        if lay == "index_grid":
            rk, ck = region["row_key"], region["col_key"]
            cells = [(idx(n, rk, ck), n) for n in names]
            ncols = max(c for (r, c), _ in cells) + 1
            nrows = max(r for (r, c), _ in cells) + 1
            px = region["pitch"][0]
            if region.get("spread_x"):
                px = (self.DW - 2 * self.MARGIN_X - mw) / max(ncols - 1, 1)
            py = region["pitch"][1]
            if ncols > 1 and px > mw:
                self.grid_gaps_x.append(px - mw)
            if nrows > 1 and py > mh:
                self.grid_gaps_y.append(py - mh)
            for (r, c), n in cells:
                x, y = x0 + c * px, base_y + r * py
                placements.append((n, x, y, orient, mw, mh))
                rx_max, top = max(rx_max, x + mw), max(top, y + mh)

        elif lay == "linear_grid":
            cols, (px, py) = region["cols"], region["pitch"]
            nrows = (len(names) + cols - 1) // max(cols, 1)
            if cols > 1 and px > mw:
                self.grid_gaps_x.append(px - mw)
            if nrows > 1 and py > mh:
                self.grid_gaps_y.append(py - mh)
            for k, n in enumerate(names):
                x, y = x0 + (k % cols) * px, base_y + (k // cols) * py
                placements.append((n, x, y, orient, mw, mh))
                rx_max, top = max(rx_max, x + mw), max(top, y + mh)

        elif lay == "single":
            py = region.get("pitch", [0, 0])[1]
            y = base_y + region.get("y_rows", 0) * py + region.get("y_pad", 0)
            placements.append((names[0], x0, y, orient, mw, mh))
            rx_max, top = max(rx_max, x0 + mw), max(top, y + mh)

        else:
            sys.exit(f"FATAL: unknown layout '{lay}' in region {region['name']}")

        self.xmax[region["name"]] = rx_max
        return placements, top

    def place_band(self, band, base_y):
        """Return (placements, band_top) for every region at vertical base_y."""
        placements, band_top = [], base_y
        for region in band["regions"]:
            ps, top = self.place_region(region, base_y)
            placements += ps
            band_top = max(band_top, top)
        return placements, band_top

    def run(self):
        placements, cursor = [], self.MARGIN_Y
        # bottom-anchored bands stack upward in list order
        for band in self.spec["bands"]:
            if band.get("anchor", "bottom") == "bottom":
                ps, top = self.place_band(band, cursor)
                placements += ps
                cursor = top + self.GAP
        # top-anchored bands float flush to the die top: measure height, then place at flush base
        for band in self.spec["bands"]:
            if band.get("anchor", "bottom") == "top":
                _, h_top = self.place_band(band, 0.0)          # dry: height above base 0
                base = max(cursor, self.DH - self.MARGIN_Y - h_top)
                ps, _ = self.place_band(band, base)            # real placement, flush to top
                placements += ps
        return placements


def audit_slivers_and_coverage(placements, die, fp, core_override=None, halo_override=None):
    """Pre-flight checks for Hard Rules 11, 12, and 13."""
    hx, hy = die.get("halo", [4.0, 4.0])
    if halo_override:
        hx, hy = [float(v) for v in halo_override.split(",")]

    core = die.get("core")
    if core_override:
        core = [float(v) for v in core_override.split(",")]

    slivers = []
    if core and len(core) == 4:
        cx0, cy0, cx1, cy1 = core
        for name, x, y, _, mw, mh in placements:
            dl, dr = x - cx0, cx1 - (x + mw)
            db, dt = y - cy0, cy1 - (y + mh)
            for edge, dist, h in (("left", dl, hx), ("right", dr, hx),
                                  ("bottom", db, hy), ("top", dt, hy)):
                if h < dist < (h + 6.0):
                    slivers.append((name, edge, dist, h))
        if slivers:
            sample = ", ".join(f"{n} ({e}={d:.2f}um vs halo {h:.1f}um)" for n, e, d, h in slivers[:3])
            print(f"[WARN Rule-11] {len(slivers)} macro edge(s) fall in the [halo, halo+6um] "
                  f"PDN-0179 sliver dead zone: {sample}. Snap < halo or >= 12um from core edge.")

    narrow_x = [g for g in fp.grid_gaps_x if 0.0 < g <= 24.0]
    if narrow_x:
        min_gx = min(narrow_x)
        rec_hx = round(min_gx / 2.0 + 0.8, 2)
        print(f"[INFO Rule-12] Narrow inter-column macro gap ({min_gx:.2f} um) detected; "
              f"pass --emit-tapcell-tcl to set tapcell -halo_width_x {rec_hx:.2f} -row_min_width 36.0.")

    macro_area = sum(mw * mh for _, _, _, _, mw, mh in placements)
    coverage = macro_area / max(die["w"] * die["h"], 1.0)
    if coverage >= 0.50:
        print(f"[INFO Rule-13] Macros cover {coverage * 100:.1f}% of die area (>= 50%); "
              f"cap hardened leaf blocks at metal6 (OBS <= metal6) to preserve horizontal metal7.")
    return slivers


def emit_tapcell_tcl(path, fp, die, halo_override=None):
    """Emit an ORFS TAPCELL_TCL override preventing inter-column PDN-0179 slivers (Hard Rule 12)."""
    hx, hy = die.get("halo", [4.0, 4.0])
    if halo_override:
        hx, hy = [float(v) for v in halo_override.split(",")]
    narrow_x = [g for g in fp.grid_gaps_x if 0.0 < g <= 24.0]
    tap_hx = round(max(hx, (max(narrow_x) / 2.0 + 0.8) if narrow_x else hx), 2)
    tap_hy = round(max(hy, 4.0), 2)
    tcl = (
        "# Auto-generated by gen_macro_placement.py (Auto-EDA Hard Rule 12)\n"
        "# Suppresses narrow inter-column standard-cell slivers that trigger PDN-0179.\n"
        "tapcell \\\n"
        "  -distance 120 \\\n"
        f"  -halo_width_x {tap_hx:.2f} \\\n"
        f"  -halo_width_y {tap_hy:.2f} \\\n"
        "  -row_min_width 36.0 \\\n"
        "  -tapcell_master \"$::env(TAP_CELL_NAME)\" \\\n"
        "  -endcap_master \"$::env(TAP_CELL_NAME)\"\n"
    )
    open(path, "w").write(tcl)
    print(f"wrote {path}: tapcell -halo_width_x {tap_hx:.2f} -halo_width_y {tap_hy:.2f} -row_min_width 36.0")


def main():
    ap = argparse.ArgumentParser(description="Auto-EDA config-driven macro placer")
    ap.add_argument("floorplan"); ap.add_argument("synth_v"); ap.add_argument("out_tcl")
    ap.add_argument("--lef", action="append", default=[], help="name=path.lef (SIZE lookup)")
    ap.add_argument("--die", default=None, help="WxH override (e.g. 4000x5000)")
    ap.add_argument("--core", default=None, help="x0,y0,x1,y1 core bbox for Rule-11 sliver check")
    ap.add_argument("--halo", default=None, help="hx,hy macro halo in um (default 4,4)")
    ap.add_argument("--emit-tapcell-tcl", default=None, help="write Rule-12 TAPCELL_TCL file")
    ap.add_argument("--strict-slivers", action="store_true", help="exit non-zero on Rule-11 sliver")
    a = ap.parse_args()

    spec = json.load(open(a.floorplan))
    src = open(a.synth_v).read()
    lefs = dict(kv.split("=", 1) for kv in a.lef)

    die = dict(spec["die"])
    if a.die:
        w, h = a.die.lower().split("x"); die["w"], die["h"] = float(w), float(h)

    sizes = {}
    for name, m in spec["macros"].items():
        if "size" in m:
            sizes[name] = tuple(m["size"])
        elif name in lefs:
            sizes[name] = lef_size(lefs[name], name)
        else:
            sys.exit(f"FATAL: macro '{name}' needs a \"size\" in the spec or --lef {name}=...")

    fp = Floorplanner(spec, src, sizes, die)
    placements = fp.run()

    # emit
    lines = ["# auto-generated packed macro placement (Auto-EDA gen_macro_placement.py)"]
    for name, x, y, orient, mw, mh in placements:
        lines.append(f"place_macro -macro_name {{{esc(name)}}} "
                     f"-location {{{x:.2f} {y:.2f}}} -orientation {orient}")
    open(a.out_tcl, "w").write("\n".join(lines) + "\n")

    # required die + fit assertion (hard rule 8: catch a too-small die BEFORE the long run)
    req_w = max(x + mw for _, x, y, _, mw, mh in placements) + fp.MARGIN_X
    req_h = max(y + mh for _, x, y, _, mw, mh in placements) + fp.MARGIN_Y
    print(f"wrote {a.out_tcl}: {len(placements)} macros placed, all region counts asserted")
    print(f"required die >= {req_w:.0f} x {req_h:.0f} um   (config die = {die['w']} x {die['h']})")
    slivers = audit_slivers_and_coverage(placements, die, fp, a.core, a.halo)
    if a.emit_tapcell_tcl:
        emit_tapcell_tcl(a.emit_tapcell_tcl, fp, die, a.halo)
    if a.strict_slivers and slivers:
        sys.exit("FATAL: Rule-11 boundary sliver detected (--strict-slivers)")
    if req_w > die["w"] or req_h > die["h"]:
        sys.exit(f"FATAL: placement does not fit die {die['w']}x{die['h']} — grow die or repack")


if __name__ == "__main__":
    main()
