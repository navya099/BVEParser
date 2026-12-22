# R5 — DXF modernization

R4 is the user-approved baseline. R5 keeps the default 12-file export unchanged, including the historical `alignment.dxf` geometry. The corrected/new drawings are opt-in.

## Usage

- GUI: check `상세 평면 및 종단 DXF 추가 출력 (R5)` before opening a route.
- CUI: `python main_cui.py "D:\\BVE\\Railway\\Route\\route.csv" -o "D:\\Export" --dxf-detail`
- API: `exporter.save(snapshot, formats=['dxf_detail'])` for the two new files only; use `(*DEFAULT_FORMATS, 'dxf_detail')` for all 14 files. `DXFDetailWriter(DXFDetailOptions(...)).write(snapshot, output_dir)` permits selective drawing and layer groups. Output directory must exist for direct Writer calls.

## New outputs

- `alignment_detail.dxf`: metre-based 2D/3D main alignment; `PLAN_2D` uses explicit XY without vertex width; `PLAN_3D` retains XYZ. `CHAINAGE` labels, station symbols and names, rail polylines by index and drawn/empty status, structure insertion points and labels by category (WALL, DIKE, POLE, FORM, ROOF, FREEOBJ). Rail segments use the visible outgoing block and the immediately adjacent rail endpoint, including RailEnd; inactive intervals do not connect. Empty rail object intervals are separate `RAIL_*_EMPTY_*` layers, not removed. The main alignment and rail 0 may overlap; use layers to control visibility. Colours deterministic.
- `profile.dxf`: X=absolute station (m), Y=exported elevation (m), 1:1, separate from plan. PROFILE, PROFILE_LABEL, PROFILE_STATION, PROFILE_STATION_TEXT, PROFILE_GRID, GROUND_REFERENCE. Ground reference is the legacy block elevation minus Track.Height, not surveyed terrain; may be disabled. Grid starts at 100m/10m spacing, adapted for very large extents.
- `DXFDetailOptions` supports plan/profile, plan_2d/plan_3d, rails, stations, structures, labels, ground_reference, profile_grid, text_height (2m default), station_radius (3m default). Text sizes and marker sizes are model units, not paper-scale standards.

## Compatibility

Original DXFManger spelling remains an alias of DXFManager. Its create_dxf signature and default geometry are preserved (including legacy 2D width interpretation); repeated calls now create a clean document. Removed unused broken BveDxfConverter and its obsolete file-input UI; use main_GUI.py or main_cui.py with a source route. There is no replacement for converting only old exported TXT files. No parser, extraction schema, legacy writer or LandXML changes. Format selection is opt-in; previously generated files are not deleted.

## Verification

- `xvfb-run -a python tests/run_r5_tests.py` (Linux) or `python tests/run_r5_tests.py` (Windows with display): 46/46 tests passed in Linux including actual Tk event loop with mocked dialogs.
- `python tests/compare_r5_outputs.py <unpacked R4 root>`: 72/72 existing files matched in six actual parser fixtures, both R5 default and opt-in. 66 byte comparisons, six DXF signatures; optional 12 DXFs reopen and audit without errors. See tests/results/r5_*.txt.
- R5 tests include explicit XY vs XYZ, absolute profile station/height, rail gap/restart and empty rail object classification, station/structure anchors, deterministic repeat, options, actual CSV CUI and GUI outputs.

## Remaining limits

Not verified in native Windows AutoCAD/Civil3D or on large real routes. DXF geometry is sampled parser geometry, not reconstructed analytic alignment. Structure marks are insertion anchors, not actual platform/wall edges, mesh, rotations or full design drawings. Stations use existing block-based station records, not exact stop markers. GroundFreeObj and R3 unsupported meshes remain unsupported. Rail segmentation uses existing snapshot flags and block adjacency. The parser's padding/legacy range differences remain. Default DXF legacy width issue intentionally preserved; select the detailed file for corrected XY. LandXML 25m issue remains. No drawing sheet, design scale, or plot template added. Existing output files may remain after failed save.
