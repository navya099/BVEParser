"""Snapshot-only metre-based CAD drawings; never reconstruct parser geometry.
Plan and profile are separate files so their coordinate systems never overlap.
"""
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
import math
import ezdxf
from .schemas import RouteExportData
from .dxf_bulk import add_lwpolyline_bulk


@dataclass(frozen=True)
class DXFDetailOptions:
    plan: bool = True
    profile: bool = True
    plan_2d: bool = True
    plan_3d: bool = True
    rails: bool = True
    stations: bool = True
    structures: bool = True
    labels: bool = True
    ground_reference: bool = True
    profile_grid: bool = True
    text_height: float = 2.0
    station_radius: float = 3.0

    def __post_init__(self):
        for value in (self.text_height, self.station_radius):
            if not math.isfinite(value) or value <= 0:
                raise ValueError('DXF text height and station radius must be finite and positive')


def _xyz(r):
    return (r.x, r.y, r.z)


def _text(value):
    # DXF TEXT is a single-line entity; prevent embedded control characters.
    return ' '.join(str(value).splitlines()).replace('\t', ' ')


def rail_segments(snapshot):
    """Visible outgoing block -> immediate next block (including RailEnd).
    drawn=0 is an empty rail object, not a physically absent track; put those
    intervals on a separate layer. Never bridge missing/inactive blocks.
    """
    stations = sorted({r.starting_distance for r in snapshot.blocks})
    next_station = dict(zip(stations, stations[1:]))
    grouped = defaultdict(dict)
    for r in snapshot.rails:
        grouped[r.rail_key].setdefault(r.starting_distance, r)
    for key, records in sorted(grouped.items()):
        points, kind = [], None
        for sta, r in sorted(records.items()):
            if not r.visible:
                if points:
                    yield key, kind, points
                    points, kind = [], None
                continue
            next_r = records.get(next_station.get(sta))
            xyz = _xyz(r)
            state = 'DRAWN' if r.drawn else 'EMPTY'
            if points and (kind != state or points[-1] != xyz):
                yield key, kind, points
                points, kind = [], None
            if not points:
                points, kind = [xyz], state
            if next_r is not None:
                points.append(_xyz(next_r))
            # Include exact RailEnd once; do not connect it to a later start.
            if next_r is None or not next_r.visible:
                yield key, kind, points
                points, kind = [], None
        if points:
            yield key, kind, points


class _Drawing:
    def __init__(self, options):
        self.options = options
        self.doc = ezdxf.new('R2010', units=6)  # metres
        self.msp = self.doc.modelspace()

    def layer(self, name, color):
        if name not in self.doc.layers:
            self.doc.layers.new(name, dxfattribs={'color': color})
        return {'layer': name}

    def poly2(self, points, layer, color):
        attrs = self.layer(layer, color)
        points = [(p[0], p[1]) for p in points]
        if len(points) > 1:
            add_lwpolyline_bulk(self.msp, points, dxfattribs=attrs)
        elif points:
            self.msp.add_point(points[0], dxfattribs=attrs)

    def poly3(self, points, layer, color):
        attrs = self.layer(layer, color)
        if len(points) > 1:
            self.msp.add_polyline3d(points, dxfattribs=attrs)
        elif points:
            self.msp.add_point(points[0], dxfattribs=attrs)

    def label(self, value, point, layer, color):
        if self.options.labels:
            self.msp.add_text(_text(value), dxfattribs={**self.layer(layer,color),
                'insert': point, 'height': self.options.text_height})

    def station(self, record, point, layer):
        self.msp.add_circle(point, self.options.station_radius,
                            dxfattribs=self.layer(layer, 6))
        self.label(record.name, (point[0]+self.options.station_radius, point[1]),
                   layer+'_TEXT', 6)

class DXFDetailManager:
    CATEGORIES = {'wall': 1, 'dike': 3, 'pole': 2, 'form': 4, 'roof': 5, 'freeobj': 6}

    def __init__(self, options=None):
        self.options = options or DXFDetailOptions()

    def create_plan(self, snapshot: RouteExportData):
        d, opt = _Drawing(self.options), self.options
        d.doc.header['$PDMODE'] = 35
        d.doc.header['$PDSIZE'] = 1.0
        points = [_xyz(r) for r in snapshot.alignments]
        if opt.plan_2d:
            d.poly2(points, 'PLAN_2D', 1)
        if opt.plan_3d:
            d.poly3(points, 'PLAN_3D', 1)
        for r in snapshot.alignments:
            d.label(f'{r.starting_distance:g}', (r.x,r.y), 'CHAINAGE', 8)
        if opt.rails:
            for key, kind, points in rail_segments(snapshot):
                # Stable ACI palette; no random colours or finite palette loop.
                color = (2,3,4,5,6,7,30,140)[key % 8] if kind == 'DRAWN' else 8
                layer = f'RAIL_{key}_{kind}'
                if opt.plan_2d:
                    d.poly2(points, layer+'_2D', color)
                if opt.plan_3d:
                    d.poly3(points, layer+'_3D', color)
        if opt.stations:
            for r in snapshot.stations:
                d.station(r, (r.x,r.y), 'STATION')
        if opt.structures:
            for r in snapshot.structures:
                category = r.category if r.category in self.CATEGORIES else 'other'
                layer = 'OBJECT_'+category.upper()
                color = self.CATEGORIES.get(category, 7)
                d.msp.add_point(_xyz(r), dxfattribs=d.layer(layer, color))
                # Labels are plan annotations, not 3D object meshes.
                name = r.object_name.replace('\\','/').rsplit('/',1)[-1]
                d.label(f'R{r.rail_key} {name}', (r.x,r.y), layer+'_TEXT', color)
        return d.doc

    def create_profile(self, snapshot: RouteExportData):
        d, opt = _Drawing(self.options), self.options
        # X=absolute STA, Y=exported elevation; no vertical exaggeration.
        d.poly2([(r.starting_distance,r.z) for r in snapshot.alignments], 'PROFILE', 1)
        levels = {r.starting_distance:r.z for r in snapshot.blocks}
        if opt.ground_reference:
            # Historical Track.Height convention; not surveyed terrain.
            points = []
            for r in snapshot.blocks:
                if math.isfinite(r.height):
                    points.append((r.starting_distance,r.z-r.height))
                elif points:
                    d.poly2(points, 'GROUND_REFERENCE', 3); points = []
            if points:
                d.poly2(points, 'GROUND_REFERENCE', 3)
        for r in snapshot.alignments:
            d.label(f'{r.starting_distance:g} / {r.z:.3f}',
                    (r.starting_distance,r.z+opt.text_height), 'PROFILE_LABEL', 8)
        if opt.profile_grid and snapshot.alignments:
            self._profile_grid(d, snapshot)
        if opt.stations:
            for r in snapshot.stations:
                if r.starting_distance in levels:
                    d.station(r, (r.starting_distance,levels[r.starting_distance]), 'PROFILE_STATION')
        return d.doc

    @staticmethod
    def _profile_grid(d, snapshot):
        sta = [r.starting_distance for r in snapshot.alignments]
        z = [r.z for r in snapshot.alignments]
        if d.options.ground_reference:
            z.extend(r.z-r.height for r in snapshot.blocks if math.isfinite(r.height))
        # Adapt spacing to keep very long routes below 1000 grid lines per axis.
        def spacing(span, base):
            return base * max(1, math.ceil(span/(base*998)))
        xmin, xmax = min(sta), max(sta)
        ymin, ymax = min(z)-10, max(z)+10
        if xmin == xmax:
            xmin -= 1; xmax += 1
        dx, dy = spacing(xmax-xmin, 100), spacing(ymax-ymin, 10)
        attrs = d.layer('PROFILE_GRID', 8)
        for k in range(math.ceil(xmin/dx), math.floor(xmax/dx)+1):
            x = k*dx
            d.msp.add_line((x,ymin),(x,ymax),dxfattribs=attrs)
        for k in range(math.ceil(ymin/dy), math.floor(ymax/dy)+1):
            y = k*dy
            d.msp.add_line((xmin,y),(xmax,y),dxfattribs=attrs)

    def write(self, snapshot, output_dir):
        path = Path(output_dir)
        if self.options.plan:
            self.create_plan(snapshot).saveas(path/'alignment_detail.dxf')
        if self.options.profile:
            self.create_profile(snapshot).saveas(path/'profile.dxf')
