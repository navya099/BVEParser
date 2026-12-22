"""역방향 0번 레일 변경 검증: 만든 CSV 를 다시 읽어 월드 좌표를 정방향과 비교한다."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_reverse import HEADER, ReverseRoundTrip
from OpenBveApi.Math.Vectors.Vector3 import Vector3
from Plugins.RouteCsvRw.network.object_shape import turns_onto_itself
from Plugins.RouteCsvRw.network.path_input import resolve_path
from Plugins.RouteCsvRw.network.rail_network import PathError, RailNetwork


def parallel(curve=''):
    """4m 옆의 1번 레일, 500~550m 의 건넘선 2번, 1000m 부터 대피선 3번"""
    lines = {0: ['.Rail 1;4;0;1', '.Sta 가역;;;;L', '.Limit 80', '.Pole 0;1;0;50;0', '.Wall 1;R;0'],
             100: ['.Stop 0'], 500: ['.Rail 2;0;0;0', '.FreeObj 0;0;-3;1;30', '.FreeObj 1;0;2;0;10'],
             525: ['.Rail 2;2;0;0'], 550: ['.RailEnd 2;4;0'], 610: ['.FreeObj 1;0;3;0.5;45'],
             800: ['.Pitch 8'], 1000: ['.Rail 3;4;0;0'], 1050: ['.Rail 3;8;0;0'],
             1100: ['.Form 3;R;0;0', '.Sta 나역;;;;L'], 1125: ['.Form 3;R;0;0'], 1200: ['.Stop 0'],
             1300: ['.Rail 3;8;0;0'], 1350: ['.RailEnd 3;4;0'], 1337: ['.FreeObj -1;0;6;0;20'],
             1500: ['.Pitch 0']}
    for item in filter(None, curve.split('|')):
        position, command = item.split(',', 1)
        lines.setdefault(int(position), []).insert(0, command)
    return HEADER + ''.join(f'{p},{command}\n' for p in sorted(lines) for command in lines[p])


CURVED_ZERO = ('0,.Rail 1;4;0;1;50,.Wall 0;L;0\n100,.Curve 400;100,.Pitch 10\n150,.Rail 1;5;0.5;0;-30\n'
               '200,.Turn 0.02,.Form 0;L;1;0\n250,.Curve -500;60,.Wall 1;R;0\n300,.RailEnd 1;6;0,.WallEnd 0\n'
               '400,.Curve 0;20\n450,.Height 2\n500,.Pitch 0\n')
CURVED = '200,.Curve 600;80|450,.Curve 0|700,.Curve -400;100|1000,.Curve 0|1375,.Curve 800;0'


class Reroute(ReverseRoundTrip):
    def reroute(self, forward, path):
        forward.reverse_path = path
        return self.reverse(forward, 'r')

    def path(self, loader, text):
        data = loader.current_route.route_data
        network = RailNetwork(data)
        return [(network.position(s.start), network.position(s.end), s.rail)
                for s in resolve_path(text, data, network)]

    def objects(self, loader, types=None):
        """자유 오브젝트의 월드 좌표와 방향"""
        route, data, result = loader.current_route, loader.current_route.route_data, []
        for i, block in enumerate(data.Blocks):
            for key, objects in block.RailFreeObj.items():
                if key and not block.Rails[key].RailStarted:
                    continue
                e = route.Tracks[key].Elements[i]
                p, d, s, u = e.WorldPosition, e.WorldDirection, e.WorldSide, e.WorldUp
                if key == 0:  # OpenBVE 의 0번 레일 물체는 블록의 현 방향을 따른다
                    q = route.Tracks[0].Elements[i + 1].WorldPosition
                    v = [q.x - p.x, q.y - p.y, q.z - p.z]
                    d = Vector3(*(c / math.hypot(*v) for c in v))
                    flat = math.hypot(d.x, d.z)
                    s = Vector3(d.z / flat, 0.0, -d.x / flat)
                    u = Vector3.cross(d, s)
                for o in objects:
                    if types is not None and o.Type not in types:
                        continue
                    a, b, c = o.Position.x, o.Position.y, o.TrackPosition - i * data.BlockInterval
                    yaw = math.atan2(d.x, d.z) + o.Yaw
                    result.append((p.x + s.x * a + u.x * b + d.x * c, p.y + s.y * a + u.y * b + d.y * c,
                                   p.z + s.z * a + u.z * b + d.z * c, math.cos(yaw), math.sin(yaw)))
        return result

    def distance_to_rail(self, loader, key, point):
        points = [p for s, p in sorted(self.points(loader, key).items())]
        best = math.inf
        for a, b in zip(points, points[1:]):
            v = [y - x for x, y in zip(a, b)]
            u = sum((p - x) * d for p, x, d in zip(point, a, v)) / sum(d * d for d in v)
            best = min(best, math.dist(point, [x + d * min(max(u, 0), 1) for x, d in zip(a, v)]))
        return best

    def test_whole_route_on_other_track(self):
        for curve in ('', CURVED):
            forward = self.load('f', parallel(curve))
            backward = self.reroute(forward, '0:1')
            self.assertEqual(self.path(forward, '0:1'), [(0, 1500, 1)])
            main, other = self.points(backward, 0), self.points(backward, 1)
            self.assertGreater(len(other), 55)
            for station in (s for s in main if s <= 1475 and s in other):
                # 곡선에서는 정방향 레일이 25m 현으로 그려지므로 호와의 차이만큼 여유를 둔다
                self.assertLess(self.distance_to_rail(forward, 1, main[station]), 0.25 if curve else 0.001)
                self.assertLess(self.distance_to_rail(forward, 0, other[station]), 0.25 if curve else 0.001)

    def test_objects_stay_in_place(self):
        for path in (None, '0:1', '0:0,700:1', '1150:3'):
            forward = self.load('f', parallel(CURVED))
            backward = self.reroute(forward, path)
            a, b = self.objects(forward), self.objects(backward, {0})
            self.assertEqual(len(a), len(b))
            for item in a:
                near = min(b, key=lambda other: math.dist(item[:3], other[:3]))
                self.assertLess(math.dist(item[:3], near[:3]), 0.003, path)
                self.assertLess(math.dist(item[3:], near[3:]), 1e-4, path)

    def test_crossover_is_found_and_driven_smoothly(self):
        forward = self.load('f', parallel())
        self.assertEqual(self.path(forward, '0:0,700:1'), [(0, 500, 0), (500, 550, 2), (550, 1500, 1)])
        backward = self.reroute(forward, '0:0,700:1')
        main = self.points(backward, 0)
        for station in (s for s in main if s <= 1475):
            rail = min(self.distance_to_rail(forward, key, main[station]) for key in (0, 1, 2))
            self.assertLess(rail, 0.25)
        # 끝까지 가면 정방향 시점의 0번 레일 위에 있다
        self.assertLess(self.distance_to_rail(forward, 0, main[1450]), 0.01)
        radii = [abs(b.CurrentTrackState.CurveRadius) for b in backward.current_route.route_data.Blocks
                 if b.CurrentTrackState.CurveRadius]
        self.assertGreater(min(radii), 200)

    def test_station_and_attributes_follow_track(self):
        forward = self.load('f', parallel())
        backward = self.reroute(forward, '1150:3')
        stations = {s.Name: s for s in backward.current_route.Stations}
        # 3번 레일의 승강장은 정방향 오른쪽 = 역방향 왼쪽. 0번을 지나는 가역은 좌우만 바뀐다
        self.assertEqual((stations['나역'].OpenLeftDoors, stations['나역'].OpenRightDoors), (True, False))
        blocks = backward.current_route.route_data.Blocks
        stops = [s.TrackPosition for b in blocks for s in b.StopPositions]
        self.assertAlmostEqual(stops[0] - stations['나역'].DefaultTrackPosition, 100, delta=1)
        self.assertAlmostEqual(stops[1] - stops[0], 1100, delta=1)
        forms = [(f.primary_rail, f.secondary_rail) for b in blocks for f in b.Forms]
        self.assertEqual(forms, [(0, -1), (0, -1)])

        backward = self.reroute(self.load('f', parallel()), '0:1')
        blocks = backward.current_route.route_data.Blocks
        self.assertEqual({(b.RailType[0], b.RailType[1]) for b in blocks[1:59]}, {(1, 0)})
        self.assertTrue(blocks[10].RailWall[0].exists and any(
            b.RailFreeObj.get(1) for b in blocks[9:12]))  # 정방향 0번의 전주

    def test_route_switches_and_files(self):
        text = parallel() + ''
        text = text.replace('500,.FreeObj 0', '500,.Switch 0;2;2;;P21;본선;건넘선\n500,.FreeObj 0', 1)
        text = text.replace('550,.RailEnd', '550,.Switch 2;1;1\n550,.RailEnd', 1)
        forward = self.load('f', text)
        expected = [(0, 500, 0), (500, 550, 2), (550, 1500, 1)]
        self.assertEqual(self.path(forward, 'route'), expected)
        file = self.base / '경로.txt'
        file.write_text(',;역\n500,.switch 0;2;2;;P21;본선;건넘선\n.raillimit 2;90;\n550,.switch 2;1;1;;P21\n',
                        encoding='cp949')
        self.assertEqual(self.path(forward, str(file)), expected)
        file.write_text('; 측점,레일\n0,0\n700, 1\n', encoding='utf-8')
        self.assertEqual(self.path(forward, str(file)), expected)

    def test_semicolon_path_file(self):
        """루트의 .txt 처럼 ; 로 나눈 파일. 읽지 못한 줄은 행 번호와 함께 알린다"""
        forward = self.load('f', parallel())
        file = self.base / '경로.txt'
        for text in ('0;0\r\n700;1;\r\n', '0,0;시점\n\n;주석\n700:1;본선\n'):
            file.write_bytes(text.encode('utf-8'))
            self.assertEqual(self.path(forward, str(file)), [(0, 500, 0), (500, 550, 2), (550, 1500, 1)])
        file.write_text('0;0\n700 1\n', encoding='utf-8')
        with self.assertRaisesRegex(PathError, '2행'):
            self.path(forward, str(file))

    def test_stated_switches(self):
        """직접 지정한 전환은 0.5m 를 넘게 떨어져 있어도 잇고, 비용이 같으면 지정한 레일을 오래 달린다"""
        forward = self.load('f', HEADER + '0,.Rail 1;0.7;0;0\n500,.Rail 1;0.7;0;0\n1000,.Pitch 0\n')
        self.assertEqual(self.path(forward, '0:0,500:1'), [(0, 500, 0), (500, 1000, 1)])
        with self.assertRaises(PathError):
            self.path(self.load('g', HEADER + '0,.Rail 1;1.2;0;0\n1000,.Pitch 0\n'), '0:0,500:1')
        together = self.load('h', HEADER + '0,.Rail 1;0;0;0\n1000,.Pitch 0\n')
        self.assertEqual(self.path(together, '0:0,500:1'), [(0, 500, 0), (500, 1000, 1)])

    def test_rail_missing_at_the_ends_is_extended(self):
        """노선 끝에서 조금 모자란 레일은 곧게 이어 달리고 원래 0번 레일은 제자리에 둔다"""
        forward = self.load('f', HEADER + '0,.Pitch 0\n100,.Rail 1;4;0;1\n300,.Curve 800\n900,.RailEnd 1;4;0\n1000,.Pitch 0\n')
        self.assertEqual(self.path(forward, '0:1,1000:1'), [(0, 1000, 1)])
        loader = self.reroute(forward, '0:1,1000:1')
        for station in range(25, 1000, 50):  # 0m 는 역방향 종점이라 points 에 없다
            point = self.points(forward, 0)[station]
            self.assertLess(self.distance_to_rail(loader, 1, point), 0.05, station)

    def test_impossible_paths_are_explained(self):
        forward = self.load('f', parallel())
        for path, message in (('0:9', '9번 레일이 노선에 없습니다'), ('9000:1', '밖입니다'),
                              ('0:3', '있는 구간: 1000~1350'), ('0:3,200:3', '측점 200 에 3번'), ('700:1,1400:0', '이어진 선로가 없습니다'),
                              ('route', '.Switch 명령이 없습니다'), ('없는파일.txt', '읽을 수 없습니다'),
                              ('100:0,100:1', '서로 다른 레일')):
            with self.assertRaises(PathError) as caught:
                self.path(forward, path)
            self.assertIn(message, str(caught.exception))
        forward.reverse_path = forward.reverse = '0:9'
        ok, error = forward.export(self.base / 'bad')
        self.assertFalse(ok)
        self.assertIn('9번 레일', error)

    def test_branches_stay_joined_to_diverging_track(self):
        """0번에서 벌어지는 중인 선로에 붙은 분기선은 블록이 밀려도 그 선로와 만난다"""
        lines = ['0,.Rail 1;40;0;0', '100,.Curve 300', '275,.Curve 0']
        lines += [f'{500 + 25 * i},.Rail 1;{40 + 4 * i};0;0' for i in range(9)]
        lines += ['600,.Rail 4;56;0;0', '625,.Rail 4;64;0;0', '650,.RailEnd 4;72;0',
                  '525,.Rail 5;50;0;0', '550,.Rail 5;52;0;0', '575,.RailEnd 5;52;0', '900,.Pitch 0']
        lines.sort(key=lambda line: float(line.split(',')[0]))
        forward = self.load('f', HEADER + '\n'.join(lines) + '\n')
        for path in ('0:1', None):
            blocks = self.reroute(forward, path).current_route.route_data.Blocks
            track = (lambda rails, side: 0.0) if path else (lambda rails, side: getattr(rails[1], side).x)
            # 역방향에서 4번은 끝나는 곳, 5번은 시작하는 곳이 1번 레일 위에 있다
            end = next(b.Rails for a, b in zip(blocks, blocks[1:])
                       if 4 in a.Rails and a.Rails[4].RailStarted and not b.Rails[4].RailStarted)
            start = next(b.Rails for b in blocks if 5 in b.Rails and b.Rails[5].RailStarted)
            self.assertAlmostEqual(end[4].RailEnd.x, track(end, 'RailEnd'), delta=0.01)
            self.assertAlmostEqual(start[5].RailStart.x, track(start, 'RailStart'), delta=0.01)

    def test_one_sided_sections_keep_their_place(self):
        """좌우가 짝이 아닌 터널은 좌우를 바꾸지 않고 같은 자리에 180도 돌려 놓는다"""
        header = HEADER.replace('.WallL(0)', '.WallL(1) sub/free.csv\n.WallR(1) sub/free.csv\n'
                                '.DikeL(1) sub/dl.csv\n.WallL(0)', 1)
        forward = self.load('f', header + '0,.Rail 1;4;0;0,.Wall 0;R;0\n100,.Curve 400\n200,.Wall 0;L;1,.Dike 1;L;1\n'
                                          '300,.WallEnd 0,.DikeEnd 1\n500,.Curve 0\n600,.Pitch 0\n')
        count = len(forward.current_route.route_data.Structure.FreeObjects)
        # 정방향에서 200~300m 블록마다 레일 위 원점에 놓인 단면
        expected = []
        for key in (0, 1):
            points = self.points(forward, key)
            for i in range(8, 12):
                a, b = points[i * 25], points[i * 25 + 25]
                yaw = math.atan2(b[0] - a[0], b[2] - a[2])
                expected.append((*a, math.cos(yaw), math.sin(yaw)))
        for path in (None, '0:1'):
            loader = self.reroute(forward, path)
            actual = self.objects(loader)
            self.assertEqual(len(actual), len(expected))
            for item in expected:
                self.assertLess(min(math.dist(item, other) for other in actual), 0.03)
            blocks = loader.current_route.route_data.Blocks
            self.assertFalse(any(w.exists and w.object_type == 1 for b in blocks
                                 for w in (*b.RailWall.values(), *b.RailDike.values())))
            self.assertTrue(any(w.exists for b in blocks for w in b.RailWall.values()))  # 좌우 한 쌍은 그대로 .Wall
        self.assertEqual(len(forward.current_route.route_data.Structure.FreeObjects), count)

    def test_gantry_poles_keep_their_place(self):
        """문형 전주는 옆으로 밀거나 뒤집지 않고 같은 자리에 180도 돌려 놓는다"""
        forward = self.load('f', HEADER.replace('.Pole(0;0)', '.Pole(1;3) sub/fl.csv\n.Pole(0;0)', 1) +
                            '0,.Rail 1;4;0;0,.Pole 0;1;1;50;3\n100,.Curve 400,.Pole 0;1;0;50;3\n'
                            '300,.PoleEnd 0\n500,.Curve 0\n600,.Pitch 0\n')
        points, expected = self.points(forward, 0), []
        for station in range(0, 300, 50):
            a, b = points[station], points[station + 25]
            yaw = math.atan2(b[0] - a[0], b[2] - a[2])
            offset = -3.8 if station < 100 else 0.0
            expected.append((a[0] + math.cos(yaw) * offset, a[1], a[2] - math.sin(yaw) * offset,
                             math.cos(yaw), math.sin(yaw)))
        for path in (None, '0:1'):
            backward = self.reroute(forward, path)
            actual = self.objects(backward)
            self.assertEqual(len(actual), 6)
            for item in expected:
                self.assertLess(min(math.dist(item, other) for other in actual), 0.03)

    def test_defined_free_objects_are_reused(self):
        """전주와 같은 파일이 .FreeObj 에 있으면 그 번호를 쓰고, 없는 것만 추가한다"""
        header = HEADER.replace('.FreeObj(0)', '.FreeObj(7) sub/P0.csv\n.FreeObj(0)', 1)
        forward = self.load('f', header.replace('sub/p0.csv', 'sub\\p0.csv') +
                            '0,.Pole 0;0;0;50;0\n100,.Pole 0;1;0;50;0\n200,.PoleEnd 0\n300,.Pitch 0\n')
        data = self.reroute(forward, None).current_route.route_data
        self.assertEqual({o.Type for b in data.Blocks for v in b.RailFreeObj.values() for o in v}, {7, 8})
        self.assertEqual(sorted(data.Structure.FreeObjects), [0, 7, 8])

    @staticmethod
    def box(left, right):
        return 'CreateMeshBuilder\n' + ''.join(
            f'AddVertex,{x},{y},{z}\n' for x in (left, right) for y in (0, 1) for z in (0, 25))

    def rail_objects(self):
        """좌우가 같은 궤도와, 0번 레일에 매단 복선 터널. 빈 오브젝트"""
        folder = self.base / 'Railway' / 'Object' / 'sub'
        (folder / 'track.csv').write_text(self.box(-1, 1))
        (folder / 'tunnel.csv').write_text(self.box(-3, 8))
        (folder / 'null.csv').write_text('')
        return HEADER.replace('.Rail(0) sub/r0.csv', '.Rail(0) sub/track.csv\n.Rail(5) sub/tunnel.csv\n'
                                                     '.Rail(6) sub/null.csv')

    def test_tunnel_on_rail_object_keeps_its_place(self):
        """레일 오브젝트로 깐 터널은 뒤집히지 않으므로 자유 오브젝트로 옮기고, 궤도는 레일로 둔다"""
        forward = self.load('f', self.rail_objects() + '0,.Rail 1;4;0;0\n100,.Rail 9;0;0;5,.Curve 500\n'
                                                       '200,.RailEnd 9;0;0\n300,.Curve 0\n500,.Pitch 0\n')
        points = self.points(forward, 0)
        expected = []
        for station in range(100, 200, 25):
            a, b = points[station], points[station + 25]
            yaw = math.atan2(b[0] - a[0], b[2] - a[2])
            expected.append((*a, math.cos(yaw), math.sin(yaw)))
        for path in (None, '0:1'):
            backward = self.reroute(forward, path)
            actual = self.objects(backward)
            self.assertEqual(len(actual), 4)
            for item in expected:
                self.assertLess(min(math.dist(item, other) for other in actual), 0.03)
            rails = backward.current_route.route_data.Structure.RailObjects
            names = {index: Path(str(o[0] if isinstance(o, list) else o)).name for index, o in rails.items()}
            self.assertEqual((names[0], names[5]), ('track.csv', 'null.csv'))

    def test_slope_objects_keep_their_attitude(self):
        """높이가 크게 바뀌는 레일의 비탈면은 25m 앞 끝점까지 같은 자리에 있어야 한다"""
        def ends(loader):
            route, data, result = loader.current_route, loader.current_route.route_data, []
            for i, block in enumerate(data.Blocks):
                for o in block.RailFreeObj.get(9, []):
                    e = route.Tracks[9].Elements[i]
                    p, d, s, u = e.WorldPosition, e.WorldDirection, e.WorldSide, e.WorldUp
                    along = o.TrackPosition - i * 25
                    cp = math.cos(o.Pitch)
                    # 물체의 앞쪽 축 (OpenBVE Transformation): Yaw 다음에 Pitch
                    x, y, z = math.sin(o.Yaw) * cp, math.sin(o.Pitch), math.cos(o.Yaw) * cp
                    result.append(tuple(
                        getattr(p, c) + getattr(s, c) * (o.Position.x + 25 * x) + getattr(u, c) * (o.Position.y + 25 * y)
                        + getattr(d, c) * (along + 25 * z) for c in 'xyz'))
            return result
        forward = self.load('f', self.rail_objects() +
                            '0,.Rail 1;4;0;0,.Rail 9;10;1;5\n25,.Rail 9;13;4;5\n50,.Rail 9;20;11;5\n'
                            '75,.Rail 9;15;5;5\n100,.Rail 9;12;-3;5,.Curve 600\n125,.RailEnd 9;11;0\n300,.Pitch 0\n')
        points = self.points(forward, 9)
        expected = []
        for station in (25, 50, 75):  # 0m 는 역방향 종점 너머라 제외
            a, b = points[station], points[station + 25]
            size = math.dist(a, b)
            expected.append(tuple(p + (q - p) * 25 / size for p, q in zip(a, b)))
        for path in (None, '0:1'):
            actual = ends(self.reroute(forward, path))
            for item in expected:
                self.assertLess(min(math.dist(item, other) for other in actual), 0.05)

    def forward(self, loader, path, name='w'):
        loader.forward_path, loader.reverse = path, False
        out = self.base / f'out_{name}'
        ok, error = loader.export(out)
        self.assertTrue(ok, error)
        (out / 'route_rerouted.csv').replace(self.routes / f'{name}.csv')
        return self.load(name)

    def test_forward_route_on_another_rail(self):
        """정방향도 지정한 선로가 0번이 되고 나머지는 월드 좌표에서 움직이지 않는다"""
        for curve in ('', CURVED):
            forward = self.load('f', parallel(curve))
            result = self.forward(forward, '0:0,700:1')
            path = [(0, 500, 0), (500, 550, 2), (550, 1500, 1)]
            for station, point in sorted(self.points(result, 0).items())[:58]:  # 1450m 까지
                rails = [r for a, b, r in path if a - 26 <= station < b + 26]
                near = min(self.distance_to_rail(forward, r, point) for r in rails)
                self.assertLess(near, 0.25, (curve, station))
            # 원래 0번 레일은 550m 뒤에 1번 자리로 간다
            for station in range(600, 1450, 50):
                self.assertLess(self.distance_to_rail(result, 1, self.points(forward, 0)[station]), 0.1)
            laid = self.points(result, 3)
            self.assertEqual((min(laid), max(laid)), (1000, 1325))
            before, after = self.objects(forward), self.objects(result, types=(0, 1))
            for item in before:
                self.assertLess(min(math.dist(item, other) for other in after), 0.05)
            self.assertEqual([s.Name for s in result.current_route.Stations], ['가역', '나역'])

    def test_forward_route_on_rail_zero_is_unchanged(self):
        forward = self.load('f', HEADER + CURVED_ZERO)
        result = self.forward(forward, '0:0')
        for key in (0, 1):
            a, b = self.points(forward, key), self.points(result, key)
            self.assertEqual([s for s in a if s < 500], [s for s in b if s < 500])
            for station, point in a.items():
                self.assertLess(math.dist(point, b[station]), 1e-3)
        for old, new in zip(forward.current_route.route_data.Blocks, result.current_route.route_data.Blocks):
            self.assertEqual(old.CurrentTrackState.CurveRadius, new.CurrentTrackState.CurveRadius)
            self.assertAlmostEqual(old.CurrentTrackState.CurveCant, new.CurrentTrackState.CurveCant)
            self.assertAlmostEqual(old.Rails[1].CurveCant if 1 in old.Rails else 0,
                                   new.Rails[1].CurveCant if 1 in new.Rails else 0)
            self.assertEqual([(k, w.exists, int(w.direction)) for k, w in old.RailWall.items()
                              if w.exists and old.Rails[k].RailStarted],
                             [(k, w.exists, int(w.direction)) for k, w in new.RailWall.items() if w.exists])
            self.assertEqual([(f.primary_rail, f.secondary_rail) for f in old.Forms],
                             [(f.primary_rail, f.secondary_rail) for f in new.Forms])

    def test_forward_route_keeps_other_commands(self):
        """역, 정차, 방송은 원문 그대로, .Switch 는 없애고 .RailLimit 은 .Limit 으로"""
        text = parallel().replace('With Track\n', 'With Train\n.Run(1) 3\nWith Track\n', 1)
        text = text.replace('100,.Stop 0', '100,.Stop 0;2;3\n120,.Announce 안내.wav;40,.Back 1', 1)
        text = text.replace('0,.Sta 가역;;;;L', '0,.Sta 가역;9.0010;9.0030;;L;;;;60;50', 1)
        text = text.replace('500,.FreeObj 0', '500,.Switch 0;2;2,.RailLimit 2;45\n500,.FreeObj 0', 1)
        text = text.replace('550,.RailEnd', '550,.Switch 2;1;1,.RailLimit 1;120\n550,.RailEnd', 1)
        text = text.replace('1500,', '1450,.Limit 70\n1500,', 1)
        forward = self.load('f', text)
        self.forward(forward, 'route')
        written = (self.routes / 'w.csv').read_text(encoding='utf-8-sig')
        self.assertNotRegex(written, r'(?i)\.(switch|raillimit)')
        for expected in ('.Run(1) 3', '.Sta 가역;9.0010;9.0030;;L;;;;60;50', '.Stop 0;2;3', '.Announce 안내.wav;40', '.Back 1'):
            self.assertIn(expected, written)
        limits = [line.strip(',') for line in written.splitlines() if line.startswith('.Limit')]
        self.assertEqual(limits, ['.Limit 80', '.Limit 45', '.Limit 120'])

    def test_forward_route_rejects_unit_of_length(self):
        forward = self.load('f', 'With Options\n.UnitOfLength 0.9144\n' + parallel())
        forward.forward_path = '0:0'
        ok, error = forward.export(self.base / 'bad')
        self.assertFalse(ok)
        self.assertIn('UnitOfLength', error)

    def test_object_symmetry(self):
        def check(name, text):
            path = self.base / name
            path.write_text(text)
            return turns_onto_itself(str(path), 25.0)
        self.assertTrue(check('a.csv', self.box(-1, 1) + 'AddFace,0,1,3,2\nSetColor,9,9,9\n'))
        self.assertTrue(check('b.csv', 'CreateMeshBuilder\nCube,1,1,12.5\nTranslate,0,0,12.5\n'))
        self.assertTrue(check('c.b3d', '[MeshBuilder]\nVertex -1,0,0\nVertex 1,0,0\nVertex 1,0,25\nVertex -1,0,25\n'))
        self.assertFalse(check('d.csv', self.box(-3, 8)))
        self.assertFalse(check('e.csv', self.box(-1, 1) + 'Rotate,0,1,0,10\n'))  # 다루지 않는 명령
        self.assertFalse(check('f.x', ''))

    def test_side_rails_reach_reversed_start(self):
        """새 0번 레일의 길이가 달라져도 옆 레일이 첫 블록부터 깔린다"""
        text = parallel(CURVED).replace('1500,.Pitch 0', '1500,.Pitch 0,.Rail 1;4;0;1')
        backward = self.reroute(self.load('f', text), '0:1')
        block = backward.current_route.route_data.Blocks[0]
        self.assertTrue(block.Rails[1].RailStarted)

    def test_objects_on_ended_rails_are_not_shown(self):
        text = HEADER + ('0,.Rail 1;4;0;0,.Dike 1;R;0,.Pole 1;0;0;25;0\n100,.RailEnd 1;4;0\n'
                         '150,.FreeObj 1;0;2\n200,.FreeObj 0;0;2\n300,.Pitch 0\n')
        backward = self.reroute(self.load('f', text), None)
        blocks = backward.current_route.route_data.Blocks
        self.assertEqual(sum(o.Type == 0 for b in blocks for v in b.RailFreeObj.values() for o in v), 1)
        # 전주는 정방향 0, 25, 50, 75m 에만 선다. 레일이 끝난 100m 에는 서지 않는다
        self.assertEqual(sum(o.Type != 0 for b in blocks for v in b.RailFreeObj.values() for o in v), 4)
        for block in blocks[:12]:
            started = 1 in block.Rails and block.Rails[1].RailStarted
            self.assertEqual(1 in block.RailDike and block.RailDike[1].exists, started)

    def test_reused_rail_number(self):
        """하선이 끝나고 같은 자리에서 다른 번호로 이어져도 따라간다"""
        forward = self.load('f', HEADER + '0,.Rail 1;4;0;0\n300,.RailEnd 1;4;0,.Rail 5;4;0;1\n600,.Pitch 0\n')
        self.assertEqual(self.path(forward, '0:1'), [(0, 300, 1), (300, 600, 5)])
        backward = self.reroute(forward, '0:1')
        main = self.points(backward, 0)
        self.assertTrue(all(abs(p[0] - 4) < 1e-6 or abs(p[2] - 4) < 1e-6 or
                            self.distance_to_rail(forward, 1, p) < 0.01 or self.distance_to_rail(forward, 5, p) < 0.01
                            for s, p in main.items() if s < 600))


def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite()
    for name in loader.getTestCaseNames(Reroute):
        if name in vars(Reroute):  # 상속한 역방향 테스트는 test_reverse.py 에서 실행한다
            suite.addTest(Reroute(name))
    return suite


if __name__ == '__main__':
    unittest.main()
