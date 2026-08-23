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
        self.MARGIN, self.GAP = die.get("margin", 80.0), die.get("gap", 60.0)
        self.insts = {name: find_instances(src, name) for name in spec["macros"]}
        for name, m in spec["macros"].items():                 # assert per-cell totals
            if "count" in m:
                got = len(self.insts[name])
                assert got == m["count"], f"expected {m['count']} {name}, got {got}"
        self.xmax = {}   # region name -> right x-extent (enables "x_after")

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
        return float(region.get("x0", self.MARGIN))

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
            px = region["pitch"][0]
            if region.get("spread_x"):
                px = (self.DW - 2 * self.MARGIN - mw) / max(ncols - 1, 1)
            py = region["pitch"][1]
            for (r, c), n in cells:
                x, y = x0 + c * px, base_y + r * py
                placements.append((n, x, y, orient, mw, mh))
                rx_max, top = max(rx_max, x + mw), max(top, y + mh)

        elif lay == "linear_grid":
            cols, (px, py) = region["cols"], region["pitch"]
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
        placements, cursor = [], self.MARGIN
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
                base = max(cursor, self.DH - self.MARGIN - h_top)
                ps, _ = self.place_band(band, base)            # real placement, flush to top
                placements += ps
        return placements


def main():
    ap = argparse.ArgumentParser(description="Auto-EDA config-driven macro placer")
    ap.add_argument("floorplan"); ap.add_argument("synth_v"); ap.add_argument("out_tcl")
    ap.add_argument("--lef", action="append", default=[], help="name=path.lef (SIZE lookup)")
    ap.add_argument("--die", default=None, help="WxH override (e.g. 4000x5000)")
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
    req_w = max(x + mw for _, x, y, _, mw, mh in placements) + fp.MARGIN
    req_h = max(y + mh for _, x, y, _, mw, mh in placements) + fp.MARGIN
    print(f"wrote {a.out_tcl}: {len(placements)} macros placed, all region counts asserted")
    print(f"required die >= {req_w:.0f} x {req_h:.0f} um   (config die = {die['w']} x {die['h']})")
    if req_w > die["w"] or req_h > die["h"]:
        sys.exit(f"FATAL: placement does not fit die {die['w']}x{die['h']} — grow die or repack")


if __name__ == "__main__":
    main()
