# 08 — Related work & references

> **In plain terms:** Other research groups have built tools that automate parts of the path
> from hardware source code to a finished chip layout ("RTL-to-GDSII"), some of them with
> AI agents. This chapter places Auto-EDA among them and lists the papers behind the benchmark
> designs, the open electronic design automation (EDA) tools, and the process design kits it
> uses.
>
> **Read this if:** you are citing Auto-EDA, comparing it with another system, or looking for the
> primary source of a tool or benchmark.

Auto-EDA builds directly on the open-source silicon ecosystem and sits alongside recent research on
modular physical-design flows and tool-interactive LLM agents. This chapter positions Auto-EDA
against the closest published systems and lists the primary references for the benchmarks, tools,
and process design kits used across the repository.

---

## Positioning in the RTL-to-GDSII literature

| Research Thread | Representative Systems | How Auto-EDA Relates |
|---|---|---|
| **Modular physical-design generators** | Stanford **mflowgen** ([Torng et al., DAC 2022](https://doi.org/10.1145/3489517.3530633)), UC Berkeley **Hammer** ([Liew et al., DAC 2022](https://doi.org/10.1145/3489517.3530672)) | Shares the computer-architecture motivation — making defensible RTL-to-GDS accessible to architecture researchers — while using only license-free open tools (`Yosys` + `ORFS` + `KLayout`) driven by coding-agent skills. |
| **Autonomous & multi-agent RTL-to-GDS** | **ChatEDA** ([Wu et al., IEEE TCAD 2024](https://doi.org/10.1109/TCAD.2024.3383347)), **MCP4EDA** ([Wang et al., 2025](https://arxiv.org/abs/2507.19570)), **ASIC-Agent** ([Allam et al., 2025](https://arxiv.org/abs/2508.15940)) | Focuses on **hierarchical multi-macro closure** rather than flat single-block flows (`block-harden` LEF/lib/GDS abstracts + a checked `OBS` layer treaty + `195`-macro packed assembly), packaged as plain `SKILL.md` files and a zero-dependency stdio MCP server instead of custom agent middleware. |
| **OpenROAD / ORFS optimization & coding agents** | UC San Diego **ORFS-agent** ([Ghose et al., 2025](https://arxiv.org/abs/2506.08332)) & **AuDoPEDA** ([Ghose et al., 2026](https://arxiv.org/abs/2601.06268)) | Complements ORFS parameter/engine optimization with multi-core **ASHA early-stopping brackets** (`bracket_runner.py`), `.odb` stage branching (`branch_from_odb.py`), and an independent signoff re-check with file hashes (`verify_signoff.py`). |
| **Stateful vs. skill-based EDA harnesses** | **FluxEDA / FluxBench** ([Deng et al., 2026](https://arxiv.org/abs/2607.17528)), UC Berkeley **CHIA** ([Cui et al., 2026](https://arxiv.org/abs/2606.27350)) | Targets several of the late-stage P&R failure modes reported by *FluxBench* — tool-version drift, silent Tcl/Makefile overrides, and router divergence — with a pinned container image, deterministic `METRICS2.1`/spatial-DRC digests, and 13 hard rules learned from real failures. |

Abbreviations in the table: RTL = register-transfer level (hardware source code); GDS / GDSII =
the final layout file format; ORFS = OpenROAD-Flow-Scripts; LEF / lib / GDS abstracts = the
outline-and-pins file, timing library, and layout that a pre-built block hands to the chip;
`OBS` = obstruction (metal areas a block occupies); MCP = Model Context Protocol (a standard way
for AI agents to call tools); ASHA = Asynchronous Successive Halving Algorithm (early stopping);
`.odb` = OpenROAD database checkpoint; P&R = place and route; DRC = design-rule check;
DAC = Design Automation Conference; TCAD = IEEE Transactions on Computer-Aided Design. See the
[glossary](GLOSSARY.md) for fuller definitions.

---

## Primary references

### Benchmark architectures replicated in `examples/`

1. **Y.-H. Chen, T. Krishna, J. S. Emer, and V. Sze**, *"Eyeriss: An Energy-Efficient Reconfigurable Accelerator for Deep Convolutional Neural Networks,"* **IEEE Journal of Solid-State Circuits (JSSC)**, vol. 52, no. 1, pp. 127–138, Jan. 2017. DOI: [`10.1109/JSSC.2016.2616357`](https://doi.org/10.1109/JSSC.2016.2616357)
2. **Y.-H. Chen, J. Emer, and V. Sze**, *"Eyeriss: A Spatial Architecture for Energy-Efficient Dataflow for Convolutional Neural Networks,"* in **Proc. ACM/IEEE 43rd Annual International Symposium on Computer Architecture (ISCA)**, Jun. 2016, pp. 367–379. DOI: [`10.1145/3007787.3001177`](https://doi.org/10.1145/3007787.3001177)

### Open-source EDA toolchain & process design kits

3. **T. Ajayi et al.**, *"Toward an Open-Source Digital Flow: First Learnings from the OpenROAD Project,"* in **Proc. 56th ACM/IEEE Design Automation Conference (DAC)**, Jun. 2019. DOI: [`10.1145/3316781.3326334`](https://doi.org/10.1145/3316781.3326334)
4. **C. Wolf, J. Glaser, and J. Kepler**, *"Yosys — A Free Verilog Synthesis Suite,"* in **Proc. Austrian Workshop on Microelectronics (Austrochip)**, Oct. 2013.
5. **M. R. Guthaus, J. E. Stine, S. Ataei, B. Chen, B. Wu, and M. Sarwar**, *"OpenRAM: An Open-Source Memory Compiler,"* in **Proc. IEEE/ACM International Conference on Computer-Aided Design (ICCAD)**, Nov. 2016. DOI: [`10.1145/2966986.2980098`](https://doi.org/10.1145/2966986.2980098)
6. **J. E. Stine et al.**, *"FreePDK: An Open-Source Variation-Aware Design Kit,"* in **Proc. IEEE International Conference on Microelectronic Systems Education (MSE)**, Jun. 2007, pp. 173–174. DOI: [`10.1109/MSE.2007.44`](https://doi.org/10.1109/MSE.2007.44)
7. **L. T. Clark et al.**, *"ASAP7: A 7-nm FinFET Predictive Process Design Kit,"* **Microelectronics Journal**, vol. 53, pp. 105–115, Jul. 2016. DOI: [`10.1016/j.mejo.2016.04.006`](https://doi.org/10.1016/j.mejo.2016.04.006)

### Modular physical design & agentic EDA systems

8. **C. Torng et al.**, *"mflowgen: A Modular Flow Generator and Ecosystem for Community-Driven Physical Design,"* in **Proc. 59th ACM/IEEE Design Automation Conference (DAC)**, Jul. 2022, pp. 1399–1402. DOI: [`10.1145/3489517.3530633`](https://doi.org/10.1145/3489517.3530633)
9. **H. Liew et al.**, *"Hammer: A Modular and Reusable Physical Design Flow Tool,"* in **Proc. 59th ACM/IEEE Design Automation Conference (DAC)**, Jul. 2022, pp. 1395–1398. DOI: [`10.1145/3489517.3530672`](https://doi.org/10.1145/3489517.3530672)
10. **H. Wu, Z. He, X. Zhang, X. Yao, S. Zheng, H. Zheng, and B. Yu**, *"ChatEDA: A Large Language Model Powered Autonomous Agent for EDA,"* **IEEE Transactions on Computer-Aided Design of Integrated Circuits and Systems (TCAD)**, vol. 43, no. 10, pp. 3184–3197, Oct. 2024. DOI: [`10.1109/TCAD.2024.3383347`](https://doi.org/10.1109/TCAD.2024.3383347)
11. **A. Ghose, A. B. Kahng, S. Kundu, and Z. Wang**, *"ORFS-agent: Tool-Using Agents for Chip Design Optimization,"* **arXiv:2506.08332**, Jun. 2025. [`https://arxiv.org/abs/2506.08332`](https://arxiv.org/abs/2506.08332)
12. **Y. Wang et al.**, *"MCP4EDA: LLM-Powered Model Context Protocol RTL-to-GDSII Automation with Backend Aware Synthesis Optimization,"* **arXiv:2507.19570**, Jul. 2025. [`https://arxiv.org/abs/2507.19570`](https://arxiv.org/abs/2507.19570)
13. **A. Allam et al.**, *"ASIC-Agent: An Autonomous Multi-Agent System for ASIC Design with Benchmark Evaluation,"* **arXiv:2508.15940**, Aug. 2025. [`https://arxiv.org/abs/2508.15940`](https://arxiv.org/abs/2508.15940)
14. **A. Ghose, J. Jang, A. B. Kahng, and J. Lee**, *"Automated QoR Improvement in OpenROAD with Coding Agents (AuDoPEDA),"* **arXiv:2601.06268**, Jan. 2026. [`https://arxiv.org/abs/2601.06268`](https://arxiv.org/abs/2601.06268)
15. **E. Cui et al.**, *"CHIA: An Open-Source Framework for Principled, Agentic AI-Driven Hardware/Software Co-Design Research,"* **arXiv:2606.27350**, Jun. 2026. [`https://arxiv.org/abs/2606.27350`](https://arxiv.org/abs/2606.27350)
16. **J. Deng, Z. Chen, X. Wei, T. Xing, C. Wen, and C. Zhuo**, *"Can AI Agents Really Complete RTL-to-GDS? Lessons from Benchmarking Tool-Interactive EDA Workflows,"* **arXiv:2607.17528**, Jul. 2026. [`https://arxiv.org/abs/2607.17528`](https://arxiv.org/abs/2607.17528)
