"""Parser -> typed export snapshot. No output file I/O."""
import math
from pathlib import Path

from OpenBveApi.Math.Vectors.Vector3 import Vector3
from .helper import (calculate_world_position, get_object_name, rail_drawn,
                     to_export_xyz, track_transformation, horizontal_direction)
from .schemas import (AlignmentRecord, StructureRecord, RouteExportData,
                      BlockRecord, RailRecord, StationRecord, FormRecord,
                      FreeObjectRecord)


class RouteDataExtractor:
    def __init__(self, current_route, data=None, *, world_position=calculate_world_position):
        self.route = current_route
        self.data = data
        self.elements = current_route.Tracks[0].Elements
        self.world_position = world_position
        self._positions = {}

    def _xyz(self, index, element):
        # Main-track world position shared between alignment and block records.
        if index not in self._positions:
            self._positions[index] = to_export_xyz(element.WorldPosition)
        return self._positions[index]

    def _track_view(self, *, alignment=True, station_index=False):
        records, by_station = [], {}
        active = alignment
        last_station = -1.0
        for i, elem in enumerate(self.elements):
            if station_index and elem is not None:
                # Preserve first match, including padding after alignment cutoff.
                by_station.setdefault(elem.StartingTrackPosition, elem)
            if not active:
                if not station_index:
                    break
                continue
            if not elem:
                raise AttributeError("선형 데이터가 비어있습니다.")
            station = elem.StartingTrackPosition
            if last_station >= 0 and station <= last_station:
                active = False
                if not station_index:
                    break
                continue
            last_station = station
            records.append(AlignmentRecord(
                station, *self._xyz(i, elem),
                *to_export_xyz(elem.WorldDirection),
                *to_export_xyz(elem.WorldSide), *to_export_xyz(elem.WorldUp),
                curve_cant=getattr(elem, 'CurveCant', 0.0),
                pitch=getattr(elem, 'Pitch', 0.0),
                radius=getattr(elem, 'CurveRadius', 0.0),
            ))
        return records, by_station

    def extract_alignment(self):
        self._positions.clear()
        return self._track_view()[0]

    def extract_structure(self):
        snapshot = RouteExportData()
        _, index = self._track_view(alignment=False, station_index=True)
        self._collect_blocks(snapshot, index, structures=True, legacy=False)
        return snapshot.structures

    def extract_legacy(self):
        self._positions.clear()
        snapshot = RouteExportData()
        self._collect_blocks(snapshot, {}, structures=False, legacy=True)
        return snapshot

    def extract(self):
        # Context belongs to one extraction. Reusing this object must not reuse
        # coordinates if the underlying parsed route was subsequently changed.
        self._positions.clear()
        records, index = self._track_view(station_index=True)
        snapshot = RouteExportData(alignments=records)
        self._collect_blocks(snapshot, index, structures=True, legacy=True)
        return snapshot

    def _collect_blocks(self, snapshot, index, *, structures, legacy):
        data = self.data
        first = max(0, data.FirstUsedBlock) if legacy else 0
        interval = getattr(data, 'BlockInterval', 25.0) if structures else None
        for i, block in enumerate(data.Blocks):
            if structures:
                distance = i * interval
                element = index.get(distance)
                if element:
                    self._collect_wall(snapshot.structures, block, element, distance)
            if legacy and first <= i < first + len(self.elements):
                self._collect_legacy_block(snapshot, block, i, i - first)
            elif legacy and not structures and i >= first + len(self.elements):
                break
        snapshot.rails.sort(key=lambda r: (r.starting_distance, r.rail_key))

    def _collect_wall(self, structures, block, track_element, starting_distance):
        data = self.data
        # 2. 벽체(RailWall) 데이터 추출 및 월드 좌표 계산
        if hasattr(block, 'RailWall') and block.RailWall:
            for rail_key, wall_data in block.RailWall.items():
                if not wall_data.exists:
                    continue
                index = wall_data.object_type
                # 헬퍼 함수를 통한 3D 월드 좌표 산출(world_pos =Vector3)
                world_pos = self.world_position(
                    origin_coord=track_element.WorldPosition,
                    track_position=track_element.StartingTrackPosition,
                    starting_distance=0.0, #wall , dike 등 오브젝트는 항상 25 고정
                    world_side=track_element.WorldSide,
                    world_up=track_element.WorldUp,
                    world_direction=track_element.WorldDirection
                )

                # 3. 레일 인덱스를 배제하고 순수 월드 좌표 기반 레코드로 적재
                x, y, z = to_export_xyz(world_pos)
                structures.append(StructureRecord(
                    starting_distance=starting_distance,
                    category="wall",
                    rail_key=rail_key,
                    object_name=get_object_name(index, data.Structure.WallL),
                    x=x, y=y, z=z
                ))

    def _collect_legacy_block(self, snapshot, block, i, n):
        data, current_route = self.data, self.route
        elem0 = self.elements[n]
        pos = elem0.WorldPosition
        starting_distance = i * data.BlockInterval
        ending_distance = starting_distance + data.BlockInterval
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
                                             visible, rail_drawn(data, block, rail_key)))
            if rail_key in block.RailFreeObj:
                rail_trans = track_transformation(rail_elem)
                for free_obj in block.RailFreeObj[rail_key]:
                    worldposition, obj_path = free_obj.CreateRailAligned(
                        data.Structure.FreeObjects, rail_pos.clone(), rail_trans,
                        starting_distance, ending_distance)
                    name = Path(obj_path).name.rsplit(".", 1)[0]
                    snapshot.free_objects.append(FreeObjectRecord(
                        free_obj.TrackPosition, rail_key, free_obj.Type, name,
                        *to_export_xyz(worldposition)))
