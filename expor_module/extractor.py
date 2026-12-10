"""Parser -> typed export snapshot. No output file I/O."""
import math

from OpenBveApi.Math.Vectors.Vector3 import Vector3
from .helper import (calculate_world_position, rail_drawn,
                     to_export_xyz, horizontal_direction)
from .structure_extractor import StructureExtractor
from .schemas import (AlignmentRecord, RouteExportData,
                      BlockRecord, RailRecord, StationRecord, FormRecord)


class RouteDataExtractor:
    def __init__(self, current_route, data=None, *, world_position=calculate_world_position):
        self.route = current_route
        self.data = data
        self.elements = current_route.Tracks[0].Elements
        self._positions = {}
        self._empty_object_cache = {}
        self.structure_extractor = StructureExtractor(current_route, data, world_position)

    def _xyz(self, index, element):
        # Main-track world position shared between alignment and block records.
        if index not in self._positions:
            self._positions[index] = to_export_xyz(element.WorldPosition)
        return self._positions[index]

    def _track_view(self):
        records = []
        last_station = -1.0
        for i, elem in enumerate(self.elements):
            if not elem:
                raise AttributeError("선형 데이터가 비어있습니다.")
            station = elem.StartingTrackPosition
            if last_station >= 0 and station <= last_station:
                break
            last_station = station
            records.append(AlignmentRecord(
                station, *self._xyz(i, elem),
                *to_export_xyz(elem.WorldDirection),
                *to_export_xyz(elem.WorldSide), *to_export_xyz(elem.WorldUp),
                curve_cant=getattr(elem, 'CurveCant', 0.0),
                pitch=getattr(elem, 'Pitch', 0.0),
                radius=getattr(elem, 'CurveRadius', 0.0),
            ))
        return records

    def extract_alignment(self):
        self._positions.clear()
        return self._track_view()

    def extract_structure(self):
        snapshot = RouteExportData()
        self._collect_blocks(snapshot, structures=True, legacy=False)
        return snapshot.structures

    def extract_legacy(self):
        self._positions.clear()
        self._empty_object_cache.clear()
        snapshot = RouteExportData()
        self._collect_blocks(snapshot, structures=False, legacy=True)
        return snapshot

    def extract(self):
        # Context belongs to one extraction. Reusing this object must not reuse
        # coordinates if the underlying parsed route was subsequently changed.
        self._positions.clear()
        self._empty_object_cache.clear()
        records = self._track_view()
        snapshot = RouteExportData(alignments=records)
        self._collect_blocks(snapshot, structures=True, legacy=True)
        return snapshot

    def _collect_blocks(self, snapshot, *, structures, legacy):
        data = self.data
        first = max(0, data.FirstUsedBlock)
        for i, block in enumerate(data.Blocks):
            n = i - first
            if n < 0:
                continue
            if n >= len(self.elements):
                break
            distance = i * data.BlockInterval
            if structures:
                self.structure_extractor.collect(block, n, distance, snapshot.structures,
                                                 free_objects=not legacy)
            if legacy:
                self._collect_legacy_block(snapshot, block, i, n, structures=structures)
        snapshot.rails.sort(key=lambda r: (r.starting_distance, r.rail_key))

    def _collect_legacy_block(self, snapshot, block, i, n, *, structures=False):
        data, current_route = self.data, self.route
        elem0 = self.elements[n]
        pos = elem0.WorldPosition
        starting_distance = i * data.BlockInterval
        x, y, z = self._xyz(n, elem0)
        dir_x, dir_z = horizontal_direction(elem0.WorldDirection)
        bearing = math.atan2(dir_z, dir_x)
        snapshot.blocks.append(BlockRecord(starting_distance, x, y, z, bearing,
                                           elem0.CurveRadius, elem0.CurveCant,
                                           block.Pitch, block.Height))
        if block.Station >= 0:
            snapshot.stations.append(StationRecord(starting_distance, x, y,
                                     current_route.Stations[block.Station].Name))
        for f in getattr(block, 'Forms', None) or []:
            snapshot.forms.append(FormRecord(starting_distance, f.primary_rail,
                                  f.secondary_rail, f.roof_type, f.form_type))
        for rail_key, rail in block.Rails.items():
            rail_elem = elem0 if rail_key == 0 else current_route.Tracks[rail_key].Elements[n]
            rail_pos = rail_elem.WorldPosition
            visible = 1 if rail_key == 0 or rail.RailStarted else 0
            out = rail_pos
            if not visible:
                ex, ey = rail.RailEnd.x, rail.RailEnd.y
                out = pos + Vector3(dir_z * ex, ey, -dir_x * ex)
            xyz = (x, y, z) if rail_key == 0 else to_export_xyz(out)
            snapshot.rails.append(RailRecord(starting_distance, rail_key, *xyz,
                                             visible, rail_drawn(data, block, rail_key, cache=self._empty_object_cache)))
            if rail_key in block.RailFreeObj:
                for record, path in self.structure_extractor.free_objects(block, n, starting_distance, rail_key, rail_elem):
                    snapshot.free_objects.append(record)
                    if structures and self.structure_extractor.element(block, n, starting_distance, rail_key, active=False) is not None:
                        self.structure_extractor.append_free(snapshot.structures, record, path)
