# Exporter Refactor R1

Baseline: BVEParser_GUI_CUI_full_fixed.zip (previous GUI/CUI integration candidate).

## Changes
- `expor_module/helper.py`: `to_export_xyz`, `track_transformation`, `horizontal_direction`, `index_track_elements`.
- `expor_module/exporter.py`: shared rail path, shared coordinate conversion, first-match station index (expected O(E+B) rather than O(E*B)), no read-only deep copy. Legacy text dump and alignment traversal intentionally retain their different bounds; no output selection change.
- `expor_module/landxml_exporter.py`: `_write_point`, `itertools.pairwise`, unchanged geometry and XML ordering.
- `expor_module/dxf_exporter.py`: no duplicate chainage list, redundant profile bounds scans removed. Active plan output unchanged.
- `schemas.py`, parser, GUI, CUI and loader unchanged. Public exporter entry points and file names retained.

## Tests (Python 3.13, Linux; real Tk under Xvfb)
```
python tests/test_adapters.py
xvfb-run -a python tests/test_integration.py
python tests/test_exporter_helpers.py
python tests/compare_exporter_outputs.py /path/to/unpacked/previous/project
```
On Windows, use `python tests/test_integration.py` without xvfb-run.
18 unit/integration tests passed. Four actual parser fixtures (CSV, RW, nonzero first station with negative curve/pitch, multirail + FreeObj) each produced 12 files matching baseline: 44 byte-identical files and 4 DXF geometry comparisons (entity order/type/layer, plan polyline vertices/widths, text coordinates and height). Test logs in `tests/results`.

## Scope / known issues
- `calculate_world_position` expects transformations with X/Y/Z attributes but the wall caller supplies Vector3 objects. Wall geometry is not changed in R1; helper test mocks this calculation and checks only extraction/indexing. Wall geometry and actual wall export remain unverified.
- Legacy inactive DXF converter has undefined loader and old interface; plan stations/profile/free objects/layout remain disabled by default. Their full rendering paths are not validated. Fixed 25m LandXML length and existing DXF coordinate/width conventions remain unchanged for compatibility.
- Windows and real large route performance/geometry are not validated. No claimed speed measurement.
