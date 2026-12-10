# R6-C-FIX1: route reference paths and Fog initialization

Baseline: user-supplied/previous R6-C release ZIP. Baseline Python source verified byte-for-byte against the comparison tree.

## Changes
- `OpenBveApi/System/Path.py`: shared BVE reference resolver for mixed separators, exact spelling first and unique case-insensitive fallback. Ambiguous matches are rejected rather than chosen arbitrarily. No persistent cache. Correct absolute path detection. Foreign Windows drive/UNC paths are not remapped on POSIX.
- `RouteLoader.py`: locate Railway/Route/Object folders regardless of case.
- `Plugins/RouteCsvRw/Preprocess.py`: use reference resolver with nested Include paths and existing offsets/encoding; missing Include (including a missing weighted alternative) or directory-as-file causes loading failure with file/line context. Detect cyclic selected Include chains, allowing repeated independent Includes.
- `Plugins/RouteCsvRw/CompatibilityObjects.py`: use same resolver for object registration, require an actual file; object misses remain diagnostic/nonfatal.
- `Plugins/RouteCsvRw/Namespaces/Track/Track.py`: instantiate independent Fog per defined block, store actual track position, preserve reset distances, clamp RGB. Last Fog command within one block wins as before; no renderer or interpolation added.
- `Plugins/RouteCsvRw/CsvRwRouteParser.py`: initial Fog color is a Color24 instance, not a bound method.

No exporter, geometry or output format changes. Audio/StationXML and legacy unsupported commands are outside FIX1. Absolute Windows Include paths are not a supported cross-platform mapping.

## Verification
- Linux / Python / ezdxf: existing 72 + new 8 tests, all 80 passed (native Tk under Xvfb with mocked dialogs).
- Six existing fixtures: 84/84 baseline output comparisons, default/detail 72/72. XML timestamps excluded; DXF geometry/attributes compared by existing comparison script. 100/500km baseline comparison not rerun in this release.
- Actual railway.zip extracted Route/경부선/무궁화호.csv: command parse reached ApplyRouteData in 20.81s (single run, not a valid end-to-end benchmark). 17,698 blocks; 15 defined Fog blocks; zero Include resolution errors; 121 missing object declarations; 246 ERROR/352 WARNING log entries. The source archive and extracted route were not edited. Instrumentation only reported the data at ApplyRouteData entry and forwarded the original implementation. Process exited 137 before route load completed; cgroup limit 4 GiB and OOM-kill counter 1 observed, last sampled process RSS 2,870,152 KiB; exact peak and isolated cause not measured. No real-route output or performance PASS claimed. Windows/CAD not tested here.

## Commands
```
python main_GUI.py
python tests/run_fix1_tests.py
python tests/compare_r6c_outputs.py <unpacked-R6-C-project-root>
python tests/probe_real_fix1.py <FIX1-project-root> <route.csv> commands
```
`commands` intentionally stops before ApplyRouteData with a diagnostic error and nonzero exit; `full` attempts normal load, potentially high memory; do not use full mode on memory-constrained systems. Main CUI load-only also runs ApplyRouteData. Logs in `tests/results/r6c_fix1/`.

Next: FIX2 distinguish missing source assets vs parser command registration; FIX3 profile dense TrackElement allocation and memory; FIX4 full route export and baseline comparison; then R6-D. Do not mark the real 441.7km route as fully verified yet.
