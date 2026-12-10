# Exporter Refactor R4 — independent format writers

Baseline: R3 ZIP, user confirmed Windows validation. No parser, geometry,
structure extraction, schema, GUI or CUI changes in R4.

## Architecture

`BVEExporter.extract(data, current_route)` returns the unchanged R3
`RouteExportData`. `BVEExporter.save(snapshot)` dispatches to TXT, CSV, JSON,
LandXML, DXF writers in the R3 order. Each writer exposes
`write(snapshot, output_dir)` and reads the snapshot, not parser objects.
Direct writer callers must create the output directory first; BVEExporter
creates it in its constructor. DXF/LandXML writers delegate to their unchanged
geometry engines. DXF's ezdxf import is deferred until DXF is requested.

`legacy_writer.write_legacy_files`, `BVEExporter.export_route_data`,
`extract_alignment`, `extract_structure`, `_save_csv`, `_save_json` and
`extract_and_save(data, current_route)` remain callable. The default export
produces the same 12 files for normal routes. Empty alignment CSV remains
skipped, empty JSON remains `[]`, TXT headers/newlines/encoding remain as R3.

## Optional selection (Python API only)

```python
exporter = BVEExporter(output_dir="output")
snapshot = exporter.extract(data, current_route)
exporter.save(snapshot, formats=["csv", "json"])
exporter.save(snapshot, formats=["dxf", "landxml"])
# Or use extract_and_save(data, current_route, formats="txt")
```

Valid names: txt, csv, json, landxml (xml alias), dxf. Case and surrounding
whitespace are normalized; duplicates are ignored. Unknown names raise
ValueError in save before any file writes; extract_and_save retains the
existing False/error-print behavior. An empty selection writes no files.
Existing unselected output files are not removed. Output is not transactional:
I/O or geometry errors may leave earlier files written, as in R3.

GUI/CUI still request all formats; no GUI or CLI format switches added.
No new dependencies. LandXML empty alignment behavior and hard-coded 25m
geometry lengths are unchanged. DXF profile/layout and structure geometry
are outside R4; R3's ground/mesh limitations remain.

## Verification

- R3 isolated test suites: 32/32 PASS (Linux/Xvfb GUI included).
- R4 writers: 7/7 PASS (independent writer equivalence and snapshot immutability,
  selection, invalid selection, Unicode and compatibility, empty outputs,
  TXT/CSV/JSON with parser/Tk/ezdxf imports blocked, facade success/failure).
- R3 vs R4: 72/72 output comparisons across six actual parser fixtures.
  66 files byte-identical; six DXF files matched modelspace entity type/layer,
  polyline coordinates/widths and text positions/heights/content. DXF metadata
  is not compared. Fixtures: CSV, RW, offset/negative curve, branch/FreeObj,
  Wall/Dike/Pole/Form/Roof/FreeObj, 20m blocks and rail restart.
- Python compileall for exporter and tests: PASS.
- Windows R4 and large real routes remain pending user validation.

```powershell
python tests/run_r4_tests.py
python tests/compare_r4_outputs.py "D:\BVEParser_R3\BVEParser-exporter_module"
```

On headless Linux use `xvfb-run -a python tests/run_r4_tests.py`.
Logs: `tests/results/r4/`.
