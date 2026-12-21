"""LandXML horizontal geometry from BVE sample endpoints (R6-2).

BVE stations are distances along the graded track. LandXML CoordGeom here
is horizontal geometry: retain the first BVE station as the datum, but use
horizontal lengths thereafter. CSV/TXT/DXF BVE stations are not modified.
"""
import math
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from itertools import pairwise
from pathlib import Path

from expor_module.schemas import AlignmentRecord


class LandXMLExporter:
    @staticmethod
    def extract_and_save(alignments: list[AlignmentRecord], save_path: str):
        root = LandXMLExporter.create_landxml_templete()
        LandXMLExporter.create_alignment_templete(root, alignments)
        LandXMLExporter.save(root, save_path)

    @staticmethod
    def create_landxml_templete():
        now = datetime.now(timezone.utc).replace(microsecond=0)
        root = ET.Element('LandXML', {
            'version': '1.2',
            'xmlns': 'http://www.landxml.org/schema/LandXML-1.2',
            'date': now.date().isoformat(), 'time': now.timetz().isoformat(),
        })
        units = ET.SubElement(root, 'Units')
        ET.SubElement(units, 'Metric', {
            'areaUnit': 'squareMeter', 'linearUnit': 'meter',
            'volumeUnit': 'cubicMeter', 'temperatureUnit': 'celsius',
            'pressureUnit': 'milliBars', 'diameterUnit': 'millimeter',
            'angularUnit': 'decimal degrees', 'directionUnit': 'decimal degrees',
        })
        return root

    @staticmethod
    def create_alignment_templete(root, data: list[AlignmentRecord]):
        if len(data) < 2:
            raise ValueError('LandXML: at least two alignment points are required')
        if any(not all(math.isfinite(v) for v in (r.starting_distance, r.x, r.y, r.radius, r.pitch)) for r in data):
            raise ValueError('LandXML: non-finite alignment data')
        # Build the geometry separately; do not attach a partially valid alignment.
        coord_geom = ET.Element('CoordGeom')
        for start, end in pairwise(data):
            step = end.starting_distance - start.starting_distance
            if not math.isfinite(step) or step <= 0:
                raise ValueError(f'LandXML: stations must increase at STA {start.starting_distance}')
            p1, p2 = (start.x, start.y), (end.x, end.y)
            try:
                if start.radius == 0:
                    LandXMLExporter.create_straight_geom(coord_geom, None, p1, p2)
                else:
                    # BVE advances a 3D track distance; horizontal arc length is
                    # step / sqrt(1 + pitch^2). It also disambiguates major arcs.
                    horizontal = step / math.hypot(1.0, start.pitch)
                    LandXMLExporter.create_curve_geom(coord_geom, None, None, p1, p2,
                                                       start.radius, expected_length=horizontal)
            except ValueError as exc:
                raise ValueError(f'LandXML: STA {start.starting_distance}: {exc}') from exc
        length = math.fsum(float(e.attrib['length']) for e in coord_geom)
        alignments = ET.SubElement(root, 'Alignments', {'name': ''})
        alignment = ET.SubElement(alignments, 'Alignment', {
            'name': 'VermouteExportedRoute', 'length': str(length),
            'staStart': str(data[0].starting_distance),
            'desc': '이 선형은 BVEEXporter에서 추출한 선형입니다.',
        })
        alignment.append(coord_geom)

    @staticmethod
    def _write_point(parent, tag, xy):
        ET.SubElement(parent, tag).text = f'{xy[1]} {xy[0]}'

    @staticmethod
    def _chord(start, end):
        dx, dy = end[0] - start[0], end[1] - start[1]
        chord = math.hypot(dx, dy)
        if not math.isfinite(chord) or chord <= 0:
            raise ValueError('coincident or invalid horizontal endpoints')
        return dx, dy, chord

    @staticmethod
    def _bearing(theta):
        # Mathematical angle (east=0, CCW) -> surveying azimuth (north=0, CW).
        bearing = (90.0 - math.degrees(theta)) % 360.0
        return 0.0 if bearing == 360.0 else bearing

    @staticmethod
    def create_straight_geom(coord_geom, start_azimuth_deg, start_coord, end_coord):
        # Keep positional signature for existing callers; endpoints are authoritative.
        dx, dy, length = LandXMLExporter._chord(start_coord, end_coord)
        line = ET.SubElement(coord_geom, 'Line', {
            'dir': str(LandXMLExporter._bearing(math.atan2(dy, dx))), 'length': str(length),
        })
        LandXMLExporter._write_point(line, 'Start', start_coord)
        LandXMLExporter._write_point(line, 'End', end_coord)

    @staticmethod
    def create_curve_geom(coord_geom, start_azimuth_deg, end_azimuth_deg,
                          start_coord, end_coord, radius, *, expected_length=None):
        # The endpoint/radius geometry avoids tan-based intersection singularities
        # at north/south headings and avoids relying on a following block's tangent.
        r = abs(radius)
        dx, dy, chord = LandXMLExporter._chord(start_coord, end_coord)
        if not math.isfinite(r) or r <= 0:
            raise ValueError('invalid curve radius')
        ratio = chord / (2.0 * r)
        if ratio >= 1.0:
            raise ValueError('arc is at least a semicircle or chord exceeds diameter; subdivide the BVE block')
        half = math.asin(ratio)
        if expected_length is not None:
            expected_delta = expected_length / r
            if not 0 < expected_delta < math.pi:
                raise ValueError('ambiguous semicircle/major arc; subdivide the BVE block')
            expected_chord = 2.0 * r * math.sin(expected_delta / 2.0)
            if not math.isclose(chord, expected_chord, rel_tol=1e-5, abs_tol=1e-6):
                raise ValueError('chord does not agree with radius, station interval and pitch')
        sign = -1 if radius > 0 else 1  # BVE positive radius turns clockwise.
        theta = math.atan2(dy, dx)
        theta_start, theta_end = theta - sign * half, theta + sign * half
        length = 2.0 * r * half
        tangent = r * math.tan(half)
        # Numerically stable small-angle ordinates.
        mid_ord = 2.0 * r * math.sin(half / 2.0)**2
        external = mid_ord / math.cos(half)
        h = r * math.cos(half)
        center = (start_coord[0] + dx/2 - sign * dy/chord*h,
                  start_coord[1] + dy/2 + sign * dx/chord*h)
        pi = (start_coord[0] + tangent * math.cos(theta_start),
              start_coord[1] + tangent * math.sin(theta_start))
        curve = ET.SubElement(coord_geom, 'Curve', {
            'rot': 'cw' if radius > 0 else 'ccw', 'chord': str(chord),
            'crvType': 'arc', 'delta': str(math.degrees(2.0 * half)),
            'dirEnd': str(LandXMLExporter._bearing(theta_end)),
            'dirStart': str(LandXMLExporter._bearing(theta_start)),
            'external': str(external), 'midOrd': str(mid_ord), 'length': str(length),
            'radius': str(r), 'tangent': str(tangent),
        })
        for tag, point in (('Start', start_coord), ('Center', center), ('End', end_coord), ('PI', pi)):
            LandXMLExporter._write_point(curve, tag, point)

    @staticmethod
    def save(root, save_file_path, filename='alignment.xml'):
        path = Path(save_file_path) / filename
        tree = ET.ElementTree(root)
        ET.indent(tree, space='  ')
        tree.write(path, encoding='utf-8', xml_declaration=True)
        print(f'[Vermoute] LandXML (Line & Curve 혼합) 변환 완료: {path}')
