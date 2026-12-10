# Exporter refactor R6-B — CSV/RW encoding stabilization

Baseline: user-approved R6-A. No changes to alignment geometry, data schemas, writer formats or default 12/optional 14 output filenames.

## Changes
- Shared `TextEncoding` resolves BOMs in longest-first order, strips BOMs when reading, maps detector aliases to valid Python codecs, tests UTF-8 strictly and uses validated legacy detector results plus Korean/Japanese heuristics for lower-confidence cases. Explicit Python codecs can override autodetection, except contradictory Unicode BOMs fail.
- `Plugin.CanLoadRoute` validates the decoded file (CSV mesh rejection still applies), stores the detected codec for `RouteLoader`, and reports path-specific decoding errors. Parser reads strictly using that codec. The detector is invoked once for a legacy root route; validation and parsing still read the root separately.
- `$Include` files use their own detector with parent-codec hint and resolve paths relative to the containing expression's source, including nested includes. Root override does not force the codec of included files.
- GUI read-only encoding selector (default auto) and CUI `--encoding` option; old API and invocation remain valid. `RouteLoader(path, encoding='cp949')` is supported.
- Legacy `Track.Station` initializes optional arrival/departure times, fixes safety-system argument index. The omitted-time case is tested in actual RW files.
- Empty rail-object detection uses shared strict decoding (including UTF-16/32); unreadable objects remain conservatively classified as drawn.

## Run
```
python main_GUI.py
python main_cui.py "D:\\BVE\\Railway\\Route\\Test.csv" -o "D:\\Export" --encoding cp949
python main_cui.py "D:\\BVE\\Railway\\Route\\Test.rw" --load-only --encoding cp932
python tests/run_r6b_tests.py
python tests/test_encoding_r6b.py
python tests/compare_r6b_outputs.py "D:\\BVEParser_R6_A"
```
On Linux run GUI tests with `xvfb-run -a`. No new dependencies.

## Verification
- Previous 54 tests passed; initial combined runner 64 tests passed; final expanded R6-B suite 11/11 passed independently (65 distinct tests across the two runs). See `tests/results/r6b/`.
- 20 actual root parsing cases (10 encodings x CSV/RW) with station-name preservation, BOM/endian checks, legacy detector call count, malformed file rejection, nested mixed includes, UTF-16 objects, non-ASCII object paths, legacy RW Station defaults, GUI/CUI selected codec and cross-encoding output parity.
- 84/84 R6-A comparisons across 6 route fixtures: 60 text/CSV/JSON byte comparisons, 6 XML comparisons ignoring creation date/time, 18 DXF modelspace geometry comparisons. Also 72 default/detail file comparisons; 189 XML elements checked.
- 42 output comparisons for UTF-8 vs CP949/CP932/UTF-16, and 14 GUI/CUI output comparisons with explicit CP932.

## Limitations
- Legacy encoding autodetection is not provably unique, especially short or mixed-language files; heuristic results may be wrong even if strict decoding succeeds. Check the UTF-8 log and station names, and select the root codec manually when needed. Different encodings inside a single file are not supported. Includes are independently detected; no per-include manual override. Full legacy encoding/command coverage, circular includes, all RW syntax variants and actual Windows routes remain unverified.
- Detection and parser each read the root file; large-file memory/time optimization belongs to R6-C. Actual Windows/CAD validation is required before final release. LandXML geometry unchanged from R6-A.
