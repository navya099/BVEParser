"""Rail-aligned object insertion anchors, not object mesh vertices."""
import math
from pathlib import Path
from .helper import calculate_world_position, get_object_name, to_export_xyz
from .schemas import StructureRecord, FreeObjectRecord


class StructureExtractor:
    def __init__(self, route, data, world_position=calculate_world_position):
        self.route, self.data, self.world_position = route, data, world_position

    def element(self, block, n, station, key, *, active=True):
        rail = block.Rails.get(key)
        if rail is None or (active and key != 0 and not rail.RailStarted):
            return None
        track = self.route.Tracks.get(key)
        if track is None or n < 0 or n >= len(track.Elements):
            return None
        elem = track.Elements[n]
        if elem is None or not math.isclose(elem.StartingTrackPosition, station, rel_tol=0, abs_tol=1e-7):
            return None
        return elem

    def position(self, elem, station, *, lateral=0.0, vertical=0.0, origin_station=None):
        return self.world_position(origin_coord=elem.WorldPosition,
            track_position=elem.StartingTrackPosition if origin_station is None else origin_station,
            starting_distance=station, world_side=elem.WorldSide,
            world_up=elem.WorldUp, world_direction=elem.WorldDirection,
            lateral=lateral, vertical=vertical)

    def free_objects(self, block, n, station, key, elem):
        """Same coordinate arithmetic as the original CreateRailAligned."""
        for obj in block.RailFreeObj.get(key, []):
            path = get_object_name(obj.Type, self.data.Structure.FreeObjects)
            if path is None:
                continue
            pos = self.position(elem, obj.TrackPosition, lateral=obj.Position.x,
                                vertical=obj.Position.y, origin_station=station)
            # Preserve legacy TXT basename behavior.
            name = Path(path).name.rsplit('.', 1)[0]
            yield FreeObjectRecord(obj.TrackPosition, key, obj.Type, name, *to_export_xyz(pos)), path

    def collect(self, block, n, station, out, *, free_objects=True):
        defs = self.data.Structure
        def add(category, key, index, dictionary, elem, lateral=0.0):
            path = get_object_name(index, dictionary)
            if path is not None:
                pos = self.position(elem, station, lateral=lateral)
                out.append(StructureRecord(station, category, key, path, *to_export_xyz(pos)))

        for attr, category in [('RailWall', 'wall'), ('RailDike', 'dike')]:
            for key, obj in getattr(block, attr, {}).items():
                if not obj.exists:
                    continue
                elem = self.element(block, n, station, key)
                if elem is None:
                    continue
                direction = obj.direction
                if direction in (-1, 0):
                    add(category, key, obj.object_type, obj.left_objects, elem)
                if direction in (0, 1):
                    add(category, key, obj.object_type, obj.right_objects, elem)

        for key, pole in (getattr(block, 'RailPole', None) or {}).items():
            interval = pole.Interval
            if not pole.Exists or not math.isfinite(interval) or interval <= 0 or not math.isfinite(pole.Location):
                continue
            if not math.isclose(station, round(station / interval) * interval, rel_tol=0, abs_tol=1e-7):
                continue
            elem = self.element(block, n, station, key)
            if elem is None:
                continue
            # Single-track poles are mirrored about their insertion anchor;
            # multi-track poles move left by 3.8m per Location unit (OpenBVE Pole.Create).
            lateral = 0.0 if pole.Mode == 0 else -3.8 * pole.Location
            add('pole', key, pole.Type, defs.Poles.get(pole.Mode), elem, lateral)

        for form in getattr(block, 'Forms', []) or []:
            primary, secondary = form.primary_rail, form.secondary_rail
            elem = self.element(block, n, station, primary)
            if elem is None:
                continue
            if secondary in (-1, -2):
                edges = [(primary, elem, 'L' if secondary == -1 else 'R')]
            elif secondary == 0:  # BVE stub, side not specified
                continue
            else:
                other = self.element(block, n, station, secondary)
                if other is None or secondary == primary:
                    continue
                delta = block.Rails[secondary].RailStart.x - block.Rails[primary].RailStart.x
                if delta == 0:
                    continue
                side = 'R' if delta > 0 else 'L'
                edges = [(primary, elem, side), (secondary, other, 'L' if side == 'R' else 'R')]
            for key, element, side in edges:
                add('form', key, form.form_type, getattr(defs, 'Form' + side, None), element)
                if form.roof_type != 0:
                    add('roof', key, form.roof_type, getattr(defs, 'Roof' + side, None), element)
            # Center meshes require deformation; do not invent their geometry.

        if free_objects:
            for key in block.Rails:
                if key not in getattr(block, 'RailFreeObj', {}):
                    continue
                elem = self.element(block, n, station, key, active=False)
                if elem is not None:
                    for record, path in self.free_objects(block, n, station, key, elem):
                        self.append_free(out, record, path)

    @staticmethod
    def append_free(out, record, path):
        out.append(StructureRecord(record.track_position, 'freeobj', record.rail_key,
                                   path, record.x, record.y, record.z))
