"""루트 결합 검증: 이어 붙인 CSV 를 다시 읽어 원본의 월드 좌표, 정의, 역과 비교한다."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_reroute
from test_reroute import CURVED, parallel
from RouteLoader import join_routes
from Plugins.RouteCsvRw.network.rail_network import RailNetwork
from Plugins.RouteCsvRw.network.route_join import NO_TIME, _with_time


class Join(unittest.TestCase):
    setUp, load = test_reroute.Reroute.setUp, test_reroute.Reroute.load
    points = staticmethod(test_reroute.Reroute.points)
    objects = test_reroute.Reroute.objects
    distance_to_rail = test_reroute.Reroute.distance_to_rail

    def join(self, *lines, fails=None):
        file = self.routes / 'join.txt'
        file.write_text('\n'.join(['; 주석', *lines]), encoding='utf-8')
        ok, error, self.warnings = join_routes(file, self.base / 'joined')
        if fails:
            self.assertFalse(ok)
            self.assertIn(fails, error)
            return None
        self.assertTrue(ok, error)
        (self.base / 'joined' / 'route_joined.csv').replace(self.routes / 'joined.csv')
        self.text = (self.routes / 'joined.csv').read_text(encoding='utf-8-sig')
        return self.load('joined')

    def write(self, name, text):
        (self.routes / f'{name}.csv').write_text(text, encoding='utf-8')

    def assertPoints(self, a, b, tolerance=0.01):
        self.assertEqual(a.keys(), b.keys())
        for key in a:
            self.assertLess(math.dist(a[key], b[key]), tolerance, key)

    def test_cut_and_join_restores_route(self):
        """한 루트를 잘라 다시 이으면 곡선 중간이어도 원본과 같다."""
        source = self.load('a', parallel(CURVED))
        end = source.current_route.route_data.TrackPosition  # 그 뒤는 노선 밖의 여분 블록이다
        within = lambda loader, key: {p: v for p, v in self.points(loader, key).items() if p < end}
        for cut in (300, 700, 1175):
            joined = self.join(f'a.csv;;{cut};', f'a.csv;{cut};;')
            for key in (0, 1, 3):
                self.assertPoints(within(source, key), within(joined, key))
            # 전주도 .FreeObj 가 되어 결합 쪽이 더 많으므로, 원본의 물체가 모두 제자리에 있는지 본다
            old, new = (self.objects(x, (0, 1)) for x in (source, joined))
            self.assertEqual(len(old), 3)
            for p in old:
                self.assertLess(min(math.dist(p, q) for q in new), 0.02)
            self.assertEqual([(s.Name, s.DefaultTrackPosition) for s in source.current_route.Stations],
                             [(s.Name, s.DefaultTrackPosition) for s in joined.current_route.Stations])

    def test_joins_on_other_rail(self):
        """1번 레일로 갈아탄 앞 루트 끝에 뒤 루트의 0번 레일이 놓인다."""
        self.load('a', parallel())
        self.load('b', parallel('100,.Curve 500;0'))
        joined = self.join('a.csv;0;800;0:0,700:1', 'b.csv')
        x, y, z = self.points(joined)[800]
        a = self.load('a').current_route.Tracks[1].Elements[32].WorldPosition
        self.assertLess(math.dist((x, y, z), (a.x, a.y, a.z)), 0.3)
        # 뒤 루트 안의 상대 위치는 그대로다
        b, network = self.load('b'), RailNetwork(joined.current_route.route_data)
        old, new = self.points(b), self.points(joined)
        for p, q in ((0, 500), (250, 1200)):
            self.assertAlmostEqual(math.dist(old[p], old[q]), math.dist(new[p + 800], new[q + 800]), 2)
        self.assertEqual(network.interval, 25.0)

    def test_joint_rounds_to_nearest_block(self):
        """갈아타며 조금 길어진 경로가 뒤 루트를 블록 하나만큼 밀지 않는다."""
        self.write('a', parallel())
        self.write('b', parallel().replace('.Sta 가역', '.Sta 다역'))
        joined = self.join('a.csv;0;800;0:0,700:1', 'b.csv')
        self.assertEqual([s.DefaultTrackPosition for s in joined.current_route.Stations][:2], [0.0, 800.0])

    def test_conflicting_indices_are_renumbered(self):
        text = parallel()
        self.write('a', text)
        self.write('b', text.replace('.Rail(1) sub/r1.csv', '.Rail(1) sub/r0.csv')
                   .replace('.FreeObj(0) ', '.FreeObj(0) sub/../').replace('.WallL(0) sub/wl.csv', '.WallL(0) sub/dl.csv'))
        a, joined = self.load('a'), self.join('a.csv;0;700;', 'b.csv;0;;')
        structure, blocks = joined.current_route.route_data.Structure, joined.current_route.route_data.Blocks
        name = lambda objects, key: Path(str(objects[key][0] if isinstance(objects[key], (list, tuple))
                                             else objects[key]).replace('\\', '/')).name
        self.assertEqual(name(structure.RailObjects, blocks[4].RailType[1]), 'r1.csv')
        self.assertEqual(name(structure.RailObjects, blocks[32].RailType[1]), 'r0.csv')
        self.assertNotEqual(blocks[4].RailType[1], blocks[32].RailType[1])
        self.assertEqual(name(a.current_route.route_data.Structure.RailObjects, 1), 'r1.csv')

    def test_same_definitions_are_shared(self):
        self.write('a', parallel())
        self.join('a.csv;0;700;', 'a.csv')
        self.assertEqual(self.text.lower().count('.rail(1)'), 1)

    def test_state_does_not_leak_over_joint(self):
        text = parallel()
        self.write('a', text + '600,.Fog 0;300;128;128;128\n600,.Wall 0;0;0\n600,.Ground 0\n')
        plain = '\n'.join(line for line in text.splitlines() if '.Limit' not in line and '.Pole' not in line)
        self.write('b', plain)
        joined = self.join('a.csv;0;700;', 'b.csv')
        blocks = joined.current_route.route_data.Blocks
        self.assertTrue(blocks[27].RailWall[0].exists)
        self.assertFalse(0 in blocks[28].RailWall and blocks[28].RailWall[0].exists)
        at_joint = self.text.split('\n700,')[1].split('\n701')[0]
        self.assertIn('.Limit 0', at_joint)
        self.assertIn('.Fog 0;0', at_joint)

    def test_station_across_joint_is_merged(self):
        self.write('a', parallel())
        joined = self.join('a.csv;0;1125;', 'a.csv;1100;;')
        self.assertEqual([s.Name for s in joined.current_route.Stations], ['가역', '나역'])

    def test_stop_of_cut_station_is_dropped(self):
        """뒤 루트에서 역이 잘리면 정차 위치도 빠지고, 같은 역이 앞 루트에 있으면 이어 쓴다."""
        stops = lambda loader: [(s.StationIndex, s.TrackPosition) for b in loader.current_route.route_data.Blocks
                                for s in b.StopPositions]
        self.write('a', parallel())
        self.write('b', parallel().replace('.Sta 가역', '.Sta 다역'))
        joined = self.join('a.csv;0;700;', 'b.csv;50;;')
        self.assertEqual([s.Name for s in joined.current_route.Stations], ['가역', '나역'])
        self.assertEqual(stops(joined), [(0, 100.0), (1, 1850.0)])
        joined = self.join('a.csv;0;1150;', 'a.csv;1150;;')
        self.assertEqual(stops(joined), [(0, 100.0), (1, 1200.0)])

    def test_wrong_side_tracks_are_reported(self):
        self.write('a', parallel())
        self.write('b', parallel().replace('.Rail 1;4;0;1', '.Rail 1;-9;0;1'))
        self.join('a.csv;0;700;', 'b.csv')
        self.assertTrue(any('이어지지 않습니다' in w for w in self.warnings))

    def stops(self, loader):
        return [(s.StationIndex, s.TrackPosition) for b in loader.current_route.route_data.Blocks
                for s in b.StopPositions]

    def test_reversed_pieces_restore_route(self):
        """거꾸로 달리는 두 구간을 이어도 선로와 물체가 원본과 같은 자리에 있다."""
        source = self.load('a', parallel(CURVED))
        for cut in (300, 700, 1175):
            joined = self.join(f'a.csv;1500;{cut};;역방향', f'a.csv;{cut};;;역방향')
            for key in (0, 1, 3):
                old = self.points(source, key)
                new = {1500 - p: v for p, v in self.points(joined, key).items()}
                both = old.keys() & new.keys()
                self.assertGreater(len(both), 10 if key == 3 else 55)
                if key == 0:
                    self.assertPoints({p: old[p] for p in both}, {p: new[p] for p in both})
                # 곡선의 옆 레일은 직각을 재는 블록이 달라 노드가 레일을 따라 밀린다. 레일에서 벗어나지는 않는다
                for p in both:
                    self.assertLess(self.distance_to_rail(source, key, new[p]), 0.02)
            old, new = (self.objects(x, (0, 1)) for x in (source, joined))
            for p in old:
                self.assertLess(min(math.dist(p, q) for q in new), 0.02)
            stations = [(s.Name, s.DefaultTrackPosition) for s in joined.current_route.Stations]
            self.assertEqual(stations, [('나역', 300.0), ('가역', 1400.0)])
            self.assertEqual(self.stops(joined), [(0, 400.0), (1, 1500.0)])
            self.assertIn('.ObjectVisibility 1', self.text)

    def test_reversed_piece_then_forward_piece(self):
        """역방향으로 와서 옆 선로로 끝나면, 뒤 루트의 0번 레일이 그 선로에 정확히 놓인다."""
        self.write('b', parallel('100,.Curve 500;0').replace('가역', '다역'))
        source = self.load('a', parallel())
        joined = self.join('a.csv;1400;200;200:1;역방향', 'b.csv')
        names = {s.Name: s.DefaultTrackPosition for s in joined.current_route.Stations}
        joint = names['다역']
        self.assertEqual(joint % 25, 0)
        e = source.current_route.Tracks[1].Elements[8].WorldPosition
        self.assertLess(math.dist(self.points(joined)[joint], (e.x, e.y, e.z)), 0.02)
        self.assertNotIn('가역', names)  # 정차 위치가 구간 밖이다

    def test_forward_piece_then_reversed_piece(self):
        """앞 루트의 끝에 역방향 구간이 이어지고, 갈아타며 생긴 어긋남은 이 접속점에 모인다."""
        self.write('a', parallel())
        self.write('b', parallel().replace('나역', '라역').replace('가역', '다역'))
        joined = self.join('a.csv;;800;', 'b.csv;1400;0;0:0,700:1;역방향')
        self.assertEqual([s.Name for s in joined.current_route.Stations], ['가역', '라역', '다역'])
        points = self.points(joined)
        for p in range(0, 1900, 25):
            self.assertAlmostEqual(math.dist(points[p], points[p + 25]), 25, 1)

    def test_reversed_piece_keeps_state_from_before_cut(self):
        for name in 'ab':
            (self.base / 'Railway' / 'Object' / 'sub' / f'{name}.png').write_bytes(b'')
        text = parallel().replace('With Track', 'With Texture\n.Background(0) sub/a.png\n.Background(3) sub/b.png\nWith Track')
        self.write('a', text + '100,.Back 3\n')
        joined = self.join('a.csv;1500;700;;역방향', 'a.csv;700;;')
        blocks = joined.current_route.route_data.Blocks
        self.assertIn(80, [round(l.speed * 3.6) for b in blocks[:32] for l in b.Limits])
        self.assertEqual(next(b.Background for b in blocks if b.Background > 0), 3)

    def test_station_edits(self):
        self.write('a', parallel())
        joined = self.join('a.csv;1500;0;;역방향', '역;나역;라역;1000;통과', '역;가역;;;정차', 'a.csv;0;900;',
                           '역;가역;마역;150;')
        self.assertEqual([s.Name for s in joined.current_route.Stations], ['라역', '가역', '마역'])
        self.assertEqual([p for _, p in self.stops(joined)], [500.0, 1500.0, 1650.0])
        self.assertIn('.Sta 라역;P', self.text)
        self.join('a.csv;0;700;', '역;없는역;;;정차', 'a.csv', fails='있는 역: 가역')
        self.join('a.csv;0;700;', '역;가역;;9000;', 'a.csv', fails='정차 측점')
        self.join('a.csv;0;700;', '역;가역;;;멈춤', 'a.csv', fails='3행')
        self.join('역;가역;;;정차', 'a.csv', 'a.csv', fails='루트 아래')

    def test_station_times_and_doors(self):
        self.write('a', parallel())
        joined = self.join('a.csv;1500;0;;역방향', '역;나역;;;정차;왼쪽;08:30:00;08.3130;45', '역;가역;;;통과;;;8:35',
                           'a.csv;0;900;', '역;가역;마역;;정차;없음;없음;24:10:05;5')
        first, passing, last = joined.current_route.Stations
        state = lambda s: (bool(s.OpenLeftDoors), bool(s.OpenRightDoors), s.ArrivalTime, s.DepartureTime, s.StopTime)
        self.assertEqual(state(first), (True, False, 30600.0, 30690.0, 45.0))
        self.assertEqual((passing.DepartureTime, passing.ArrivalTime), (30900.0, -1.0))
        self.assertIn('.Sta 가역;P;08.3500', self.text)
        self.assertEqual(state(last), (False, False, -1.0, 87005.0, 5.0))
        for line, message in (('역;가역;;;;위쪽', '3행'), ('역;가역;;;;;25시', '시각'), ('역;가역;;;;;08:60', '시각'),
                              ('역;가역;;;;;;;3', '정차 시간'), ('역;가역;;;;;09:00;08:59', '이릅니다'),
                              ('역;가역;;;통과;;09:00', '통과역')):
            self.join('a.csv;0;700;', line, 'a.csv', fails=message)

    def test_station_time_keeps_type(self):
        # 종착, 방향 전환, 플레이어 정차 표시는 시각을 바꾸거나 지워도 남는다
        for value, modes, new, none in (('T:08.30', 'TCJ', 'T:09.0000', 'T'), ('=', 'TCJ', 'T:09.0000', 'T'),
                                        ('c', 'TCJ', 'C:09.0000', 'C'), ('J:3:08.30', 'TCJ', 'J:3:09.0000', 'J:3'),
                                        ('S:08.30', 'BS', 'S:09.0000', 'S'), ('08.3000', 'BS', '09.0000', ''),
                                        ('', 'BS', '09.0000', '')):
            self.assertEqual((_with_time(value, 32400.0, modes), _with_time(value, NO_TIME, modes)), (new, none), value)

    def test_errors(self):
        self.write('a', parallel())
        self.join('a.csv', fails='두 줄 이상')
        self.join('a.csv', '없음.csv', fails='루트 파일이 없습니다')
        self.join('a.csv;0;가', 'a.csv', fails='2행')
        self.join('a.csv;0;999999', 'a.csv', fails='벗어나')
        self.join('a.csv;0;700;0:77', 'a.csv', fails='77')
        self.join('a.csv;;0;700:0', 'a.csv', fails='시작과 끝 측점이 0 으로 같습니다')
        self.join('a.csv;700;0;', 'a.csv', fails='"역방향" 을 적으세요')
        self.join('a.csv;0;700;;역방향', 'a.csv', fails='큰 측점을 먼저')
        self.join('a.csv;0;700;;거꾸로', 'a.csv', fails='다섯째 칸')


if __name__ == '__main__':
    unittest.main()
