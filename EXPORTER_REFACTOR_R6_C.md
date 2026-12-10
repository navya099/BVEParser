# R6-C Performance and stability

R6-B was approved by the user. This candidate preserves the existing parser geometry, formats and public loader/exporter API.

Environment: Linux-6.18.64-x86_64-with-glibc2.41, Python 3.13.5, ezdxf 1.4.4, numpy 2.3.5.

Synthetic CSV, 25m blocks, two rails, alternating 1500m curves and ±10‰ grades. All 14 outputs; fresh process per length. Timings exclude imports and final cleanup, and each length is measured once. Includes parser end padding. Peak RSS is the entire process lifetime high-water mark. This is not a real-route or Windows benchmark.

| km | blocks | R6-B load (s) | R6-C load (s) | R6-B total (s) | R6-C total (s) | peak RSS B/C (MiB) |
|---:|---:|---:|---:|---:|---:|---:|
| 10 | 426 | 0.104 | 0.093 | 0.575 | 0.528 | 124.9 / 121.4 |
| 50 | 2026 | 0.363 | 0.223 | 1.683 | 1.521 | 140.3 / 140.0 |
| 100 | 4026 | 0.601 | 0.481 | 2.992 | 3.288 | 165.7 / 165.5 |
| 300 | 12026 | 1.952 | 1.512 | 10.018 | 8.370 | 263.3 / 269.5 |
| 500 | 20026 | 3.569 | 2.529 | 21.739 | 13.465 | 357.3 / 359.8 |

## Changes
- Bulk LWPOLYLINE insertion via feature-detected packed-array extend, public set_points fallback. Original width semantics retained for legacy DXF.
- Conservative TrackElement and Vector2 copy fast paths; deep copy fallback for extensions, events and shared references. Avoid discarded default state allocations.
- Avoid unused main-track transformations and repeated rail-key list creation.
- Release the global Plugin.CurrentRoute reference only if owned by the unloading plugin; RouteLoader retains its own route until disposed. This does not enable concurrent parsing.
- Trial CSV optimization reverted; no geometry/encoding changes.

## Verification
- 72/72 tests passed (Linux/Xvfb); 84/84 standard fixture files matched, plus 28/28 files for 100/500km synthetic routes. 72 default/detail file comparisons also matched. DXF signatures and audits; XML creation timestamps excluded.
- Three 100km runs in the same process: post-GC RSS B 155.59/155.93/157.14 MiB; C 152.12/153.12/155.13 MiB. Small RSS increase remains; no claim of zero leaks. Repeated runs not used for speed comparison (large-output verification was running concurrently for part of the measurements).
- 100km single-run total time increased; 300/500km peak RSS slightly increased. No guarantee of speed or memory improvement on every route.
- Windows/AutoCAD/Civil3D, real large routes, other ezdxf versions, and long-duration memory behavior remain unverified. Existing output failure recovery is deferred to R6-D. Root file is still read twice; duplicate file I/O optimization deferred.

## Commands
```powershell
python tests/run_r6c_tests.py
python tests/compare_r6c_outputs.py "D:\BVEParser_R6_B"
python tests/compare_large_r6c.py "D:\BVEParser_R6_B" --km 100 500
python tests/benchmark_r6c.py --km 10 50 100 300 500
python tests/benchmark_r6c.py --km 100 --repeat 3
```

Raw logs: tests/results/r6c/. On Linux use xvfb-run -a for GUI tests. RSS fields are unavailable on Windows without a separate monitoring tool.
