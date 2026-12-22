<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# ADR-0002: Build, test and run in Linux x86_64 containers, CPU only

- Status: Accepted
- Date: 2026-12-18
- Deciders: Paris Kasidiaris

## Context
The Π2 software must run on a CPU-only Linux machine from a clean clone with one command. Development happens on
macOS, including an Intel iMac (2017, macOS 13). PyTorch publishes no macOS x86_64 wheels after 2.2.2, and
Docling depends on PyTorch, so the stack cannot run natively there. Docker Desktop supports only the
current and two previous macOS releases, which excludes Ventura; Colima runs on macOS 13 and Intel.

## Decision
All building, testing and running happens in Linux x86_64 containers: a development image and a release
image (`Dockerfile`, pinned base by digest). No code, script or test may depend on macOS. No GPU paths;
torch is the CPU build.

## Consequences
Same environment for developers and CI. Bind mounts on macOS are slow: keep the virtualenv and
model caches in container volumes. The container VM needs ≥ 16 GB RAM and 4 CPUs.

## Alternatives considered
- Native macOS development — impossible on Intel for PyTorch; diverges from the target.
- GPU support — out of scope for the client's environment.
