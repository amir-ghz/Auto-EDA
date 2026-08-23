---
name: rtl-verify
description: >
  Prove each functional block is bit-exact against a golden model with Icarus Verilog BEFORE
  synthesis — especially optimized variants (folded/pipelined) vs their spatial/combinational
  reference. Use whenever RTL changes or a block is optimized for area.
---

# Skill: rtl-verify

**Goal:** no block reaches synthesis until it is proven, bit-exact, to compute the same
function as a trusted golden reference across a vector suite. An area-optimized block that is
10× smaller is worthless if it is wrong.

## When to run
- A new functional block was written.
- A block was *optimized* (spatial → folded recirculating; combinational MAC →
  pipelined; unrolled → time-multiplexed). **This is the high-risk case** — the optimization
  is only legitimate if the function is unchanged.
- Before any block-harden run.

## Procedure

1. **Identify the golden reference.** Either a known-good RTL (the spatial/unrolled version) or
   a software model (Python/C) that defines the intended function. If optimizing, the *original*
   RTL is the golden.

2. **Write a self-checking testbench** (`sim/tb_<block>.v`) that:
   - drives a representative + adversarial vector set (zeros, max, random, boundary, the
     pathological cases the block exists to handle),
   - instantiates BOTH the golden and the optimized DUT on the same inputs,
   - compares outputs cycle-appropriately (account for pipeline latency), and
   - prints `PASS n/n` / `FAIL` with the first mismatching vector.

3. **Run it:**
   ```bash
   IVERILOG=/path/to/oss-cad-suite/bin/iverilog
   VVP=/path/to/oss-cad-suite/bin/vvp
   $IVERILOG -g2012 -o /tmp/tb_<block>.out rtl/<block>.v rtl/<golden>.v sim/tb_<block>.v
   $VVP /tmp/tb_<block>.out
   ```

4. **Gate:** require `PASS N/N` on the full suite. Record the vector count in the block's notes
   (e.g. "folded variant: bit-exact on all vectors vs the spatial reference"). A partial pass is a fail.

5. **Only then** hand the block to [`block-harden`](../block-harden/SKILL.md).

## Traps
- **Latency mismatch:** a pipelined DUT produces the same values *later*. Align the comparison
  to the DUT's latency; don't compare same-cycle and declare a false failure.
- **Under-tested corners:** test the degenerate inputs for your block's function (for sort or
  merge logic: duplicate keys, already-sorted, reverse-sorted, all-equal). Folded and
  time-multiplexed logic breaks at the corners, not in the middle.
- **Golden drift:** if you edit the golden to "match" the DUT, you've defeated the test. The
  golden is frozen; the DUT conforms to it.

## Output
A recorded, reproducible bit-exact result per block, referenced in the build log.
This is the foundation of the reproducibility guarantee — the physical design is only
meaningful if the RTL it implements is correct.
