"""Serialize the original eight TXT files with R1-compatible formatting."""
import os
from ..schemas import RouteExportData


def write_legacy_files(snapshot: RouteExportData, output_dir):
    blocks = snapshot.blocks
    files = {
        "rail_info.txt": (f"{r.starting_distance},{r.rail_key},{r.x},{r.y},{r.z},{r.visible},{r.drawn}" for r in snapshot.rails),
        "form_info.txt": (f"{r.starting_distance},{r.primary_rail},{r.secondary_rail},{r.roof_type},{r.form_type}" for r in snapshot.forms),
        "curve_info.txt": (f"{r.starting_distance},{r.radius},{r.cant}" for r in blocks),
        "pitch_info.txt": (f"{r.starting_distance},{r.pitch}" for r in blocks),
        "bve_coordinates.txt": (f"{r.x}, {r.y}, {r.z}" for r in blocks),
        "bve_stationcoordinates.txt": (f"{r.starting_distance},{r.x},{r.y},{r.name}" for r in snapshot.stations),
        "bve_freeobjcoordinates.txt": (f"{r.track_position},{r.rail_key},{r.object_type},{r.name},{r.x},{r.y},{r.z}" for r in snapshot.free_objects),
    }
    for fname, lines in files.items():
        _write_all_lines(os.path.join(output_dir, fname), lines)
    def alignment_lines():
        yield "측점,X,Y,Z,Bearing,Radius,Cant,Pitch,height"
        for r in blocks:
            yield f"{r.starting_distance},{r.x},{r.y},{r.z},{r.bearing},{r.radius},{r.cant},{r.pitch},{r.height}"
    _write_all_lines(os.path.join(output_dir, "bve_alignment.txt"), alignment_lines())


def _write_all_lines(path, lines):
    # Match Util.write_all_lines, including platform newline translation.
    with open(path, 'w', encoding='utf-8') as f:
        for line in lines:
            f.write(line + '\n')


class TXTWriter:
    def write(self, snapshot: RouteExportData, output_dir):
        write_legacy_files(snapshot, output_dir)
