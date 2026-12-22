"""역방향 변환 왕복 검증: 정방향 -> 역방향 CSV -> 다시 파싱한 좌표를 비교한다."""
import copy
import math
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from RouteLoader import RouteLoader
from expor_module.exporter import BVEExporter

OBJECTS = 'r0 r1 wl wr dl dr fl fr rl rr p0 p1 free g0 g1'.split()
HEADER = '''With Route
.Comment 시험 노선
With Structure
.Rail(0) sub/r0.csv
.Rail(1) sub/r1.csv
.WallL(0) sub/wl.csv
.WallR(0) sub/wr.csv
.DikeL(0) sub/dl.csv
.DikeR(0) sub/dr.csv
.FormL(0) sub/fl.csv
.FormR(0) sub/fr.csv
.RoofL(1) sub/rl.csv
.RoofR(1) sub/rr.csv
.Pole(0;0) sub/p0.csv
.Pole(1;0) sub/p1.csv
.FreeObj(0) sub/free.csv
.Ground(0) sub/g0.csv
.Ground(1) sub/g1.csv
With Texture
.Background(0) sub/b0.bmp
.Background(1) sub/b1.bmp
With Track
'''
FULL = '''0,.Sta 가역;;;;L,.Pitch 0,.Rail 1;4;0;1
25,.FreeObj 0;0;3;1;30;5;2
50,.Pitch 10,.Pole 0;0;0;25;0,.Wall 0;L;0
75,.Stop 0
100,.Curve 400;100,.Dike 1;R;0,.Turn 0.02
110,.FreeObj 1;0;-2;0;0
150,.Rail 1;5;0.5;0
200,.WallEnd 0,.PoleEnd 0,.Back 1,.Limit 60
250,.Curve 0;0,.Pitch -5,.RailEnd 1;6;0,.DikeEnd 1
300,.Rail 2;-4;0;0,.Ground 1,.Form 0;L;1;0,.Rail 1;4;0;0
325,.Form 0;L;1;0,.RailType 0;1,.Height 2
350,.Pole 0;1;0;50;0
400,.Sta 나역;;;;R,.Limit 0,.PoleEnd 0,.Height 1
440,.FreeObj -1;0;7;0;0
450,.Stop 0;3;4;8
500,.FreeObj 0;0;2;0;0
'''


class ReverseRoundTrip(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.routes = self.base / 'Railway' / 'Route'
        self.routes.mkdir(parents=True)
        objects = self.base / 'Railway' / 'Object' / 'sub'
        objects.mkdir(parents=True)
        for name in OBJECTS:
            (objects / f'{name}.csv').write_text('CreateMeshBuilder\nCube,1,1,1\n')
        for name in ('b0', 'b1'):
            (objects / f'{name}.bmp').write_bytes(b'BM')

    def load(self, name, text=None, **options):
        path = self.routes / f'{name}.csv'
        if text is not None:
            path.write_text(text, encoding='utf-8')
        loader = RouteLoader(path, **options)
        self.addCleanup(loader.close)
        ok, error = loader.load()
        self.assertTrue(ok, error)
        return loader

    def reverse(self, loader, name):
        out = self.base / f'out_{name}'
        loader.reverse = True
        ok, error = loader.export(out)
        self.assertTrue(ok, error)
        (out / 'route_reversed.csv').replace(self.routes / f'{name}.csv')
        return self.load(name)

    @staticmethod
    def points(loader, key=0):
        """{측점: 좌표} (레일이 놓인 구간의 시작점)"""
        data = loader.current_route.route_data
        first = max(0, data.FirstUsedBlock)
        result = {}
        for index, block in enumerate(data.Blocks[first:]):
            if key in block.Rails and block.Rails[key].RailStarted:
                e = loader.current_route.Tracks[key].Elements[index]
                p = e.WorldPosition
                result[round(e.StartingTrackPosition, 6)] = (p.x, p.y, p.z)
        return result

    @staticmethod
    def structures(loader):
        route = loader.current_route
        return BVEExporter(str(Path(tempfile.gettempdir()) / 'bve_reverse_test')).extract_structure(
            route.route_data, route)

    def assertSamePoint(self, a, b, delta=1e-4):
        self.assertLess(math.dist(a, b), delta, (a, b))

    def assertMirrored(self, forward, backward, length, key=0, delta=1e-4):
        a, b = self.points(forward, key), self.points(backward, key)
        shared = [s for s in a if 0 <= length - s and round(length - s, 6) in b]
        self.assertTrue(shared)
        for station in shared:
            self.assertSamePoint(a[station], b[round(length - station, 6)], delta)
        return shared

    def test_alignment_matches(self):
        forward = self.load('f', HEADER + FULL)
        backward = self.reverse(forward, 'r')
        self.assertEqual(len(self.assertMirrored(forward, backward, 500)), 21)
        self.assertMirrored(forward, backward, 500, key=2)

    def test_two_reversals_restore_route(self):
        forward = self.load('f', HEADER + FULL)
        twice = self.reverse(self.reverse(forward, 'r'), 'rr')
        for key in (0, 1, 2):
            a, b = self.points(forward, key), self.points(twice, key)
            for station in (s for s in a if s < 500):
                # 옆 레일은 꺾임(.Turn)에서 재는 방향이 달라져 1cm 남짓 차이가 난다
                self.assertSamePoint(a[station], b[station], 1e-4 if key == 0 else 0.02)
        def view(loader):
            # 전주는 역방향에서 자유 오브젝트로 적힌다
            return sorted((s.starting_distance, s.category.replace('pole', 'freeobj'), s.rail_key, Path(s.object_name).name,
                           round(s.x, 3) + 0.0, round(s.y, 3) + 0.0, round(s.z, 3) + 0.0)
                          for s in self.structures(loader) if s.starting_distance <= 500)
        a, b = view(forward), view(twice)
        self.assertEqual([item[:4] for item in a], [item[:4] for item in b])
        for x, y in zip(a, b):
            self.assertSamePoint(x[4:], y[4:], 0.02)
        a, b = forward.current_route.route_data.Blocks, twice.current_route.route_data.Blocks
        for i in range(20):
            for name in ('Pitch', 'Turn'):
                self.assertAlmostEqual(getattr(a[i], name), getattr(b[i], name), places=6)
            self.assertAlmostEqual(a[i].Height, b[i].Height, places=5)
            self.assertAlmostEqual(a[i].CurrentTrackState.CurveCant, b[i].CurrentTrackState.CurveCant, places=6)

    def test_structures_stay_in_place(self):
        forward = self.load('f', HEADER + FULL)
        backward = self.reverse(forward, 'r')
        a, b = self.structures(forward), self.structures(backward)
        self.assertEqual(*(Counter(s.category.replace('pole', 'freeobj') for s in items) for items in (a, b)))
        poles = [sorted((round(s.x, 3) + 0.0, round(s.y, 3) + 0.0) for s in items
                        if 'p0' in s.object_name) for items in (a, b)]
        self.assertEqual(*poles)

    def test_limits_keep_their_section(self):
        forward = self.load('f', HEADER + FULL)
        backward = self.reverse(forward, 'r')
        limits = [(l.TrackPosition, l.speed) for block in backward.current_route.route_data.Blocks
                  for l in block.Limits]
        self.assertEqual([p for p, _ in limits], [0, 100, 300])
        self.assertTrue(math.isinf(limits[0][1]) and math.isinf(limits[2][1]))
        self.assertAlmostEqual(limits[1][1] * 3.6, 60)

    def test_stations(self):
        forward = self.load('f', HEADER + FULL)
        backward = self.reverse(forward, 'r')
        stations = backward.current_route.Stations
        self.assertEqual([(s.Name, s.DefaultTrackPosition) for s in stations], [('나역', 50), ('가역', 425)])
        self.assertEqual([(s.OpenLeftDoors, s.OpenRightDoors) for s in stations], [(True, False), (False, True)])
        stops = [s for b in backward.current_route.route_data.Blocks for s in b.StopPositions]
        self.assertEqual([(s.TrackPosition, s.Cars) for s in stops], [(100, 8), (500, 0)])

    def test_station_without_stop_is_kept(self):
        backward = self.reverse(self.load('f', HEADER + '0,.Sta A\n100,.Sta B\n200,.Pitch 0\n'), 'r')
        self.assertEqual([s.Name for s in backward.current_route.Stations], ['B', 'A'])

    def test_length_not_multiple_of_block(self):
        forward = self.load('f', HEADER + '0,.Pitch 5\n50,.Curve 500;0\n60,.FreeObj 0;0;2\n110,.Pitch 5\n')
        backward = self.reverse(forward, 'r')
        self.assertMirrored(forward, backward, 125)
        obj = [o for b in backward.current_route.route_data.Blocks for os in b.RailFreeObj.values() for o in os]
        # 곡선에서는 양쪽 접선 방향이 달라 월드 좌표를 지키려면 측점이 조금 달라진다
        self.assertEqual(len(obj), 1)
        self.assertAlmostEqual(obj[0].TrackPosition, 65, delta=0.2)

    def test_block_length_and_late_start(self):
        text = 'With Options\n.BlockLength 20\n' + HEADER + '100,.Curve 300;50\n200,.Pitch 12\n300,.Curve 0\n'
        forward = self.load('f', text)
        backward = self.reverse(forward, 'r')
        self.assertEqual(len(self.assertMirrored(forward, backward, 300)), 11)

    def test_object_visibility(self):
        backward = self.reverse(self.load('f', HEADER + '100,.Pitch 0\n'), 'r')
        self.assertEqual(backward.current_route.AccurateObjectDisposal, 1)

    def test_signed_cant(self):
        text = 'With Options\n.CantBehavior 1\n' + HEADER + '0,.Curve 300;-50\n100,.Curve 0;20\n200,.Curve -400;30\n300,.Pitch 0\n'
        forward = self.load('f', text)
        backward = self.reverse(forward, 'r')
        a, b = (l.current_route.route_data.Blocks for l in (forward, backward))
        for i in range(12):
            self.assertAlmostEqual(a[i].CurrentTrackState.CurveCant, -b[11 - i].CurrentTrackState.CurveCant)

    def test_pole_interval_out_of_phase(self):
        forward = self.load('f', HEADER + '0,.Pole 0;0;1;50;0\n125,.Pitch 0\n')
        backward = self.reverse(forward, 'r')
        def stations(loader):
            return sorted(s.starting_distance for s in self.structures(loader)
                          if s.category in ('pole', 'freeobj') and s.starting_distance <= 125)
        self.assertEqual(stations(forward), [0, 50, 100])
        self.assertEqual(stations(backward), [25, 75, 125])
        self.assertNotIn('.Pole', (self.routes / 'r.csv').read_text(encoding='utf-8-sig'))

    def test_forward_data_is_untouched(self):
        forward = self.load('f', HEADER + FULL)
        before = copy.deepcopy([(vars(b), b.RailPole) for b in forward.current_route.route_data.Blocks[:21]])
        self.reverse(forward, 'r')
        after = [(vars(b), b.RailPole) for b in forward.current_route.route_data.Blocks[:21]]
        self.assertEqual([repr(x[1]) for x in before], [repr(x[1]) for x in after])
        self.assertEqual([repr(x[0]['Rails']) for x in before], [repr(x[0]['Rails']) for x in after])
        self.assertEqual([repr(x[0]['CurrentTrackState']) for x in before],
                         [repr(x[0]['CurrentTrackState']) for x in after])

    def test_preview_loads_and_exports(self):
        loader = self.load('f', HEADER + FULL, preview_only=True)
        ok, error = loader.export(self.base / 'preview')
        self.assertTrue(ok, error)
        with self.assertRaises(ValueError):
            RouteLoader(self.routes / 'f.csv', preview_only=True, reverse=True)


if __name__ == '__main__':
    unittest.main()
