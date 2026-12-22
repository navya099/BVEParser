"""OpenBVE 원본(C#) 동작과 어긋났던 파서 부분의 회귀 테스트."""
import math
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from OpenBveApi.Math.Math import NumberFormats
from Plugins.RouteCsvRw.Functions import Parser4
from RouteLoader import RouteLoader


class ParserParity(unittest.TestCase):
    def load(self, text, name='route.csv'):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name) / 'Railway'
        (base / 'Object').mkdir(parents=True)
        (base / 'Route').mkdir()
        (base / 'Object' / 'rail.csv').write_text('CreateMeshBuilder\nCube,1,1,1\n')
        path = base / 'Route' / name
        path.write_text(text, encoding='utf-8')
        loader = RouteLoader(path)
        self.addCleanup(loader.close)
        ok, error = loader.load()
        self.assertTrue(ok, error)
        return loader.current_route

    def test_turn_rotates_track(self):
        route = self.load('With Track\n0,.Pitch 0\n50,.Turn 1\n100,.Pitch 0\n')
        start, turn, after = (route.Tracks[0].Elements[i].WorldPosition for i in (0, 2, 3))
        a = (turn.x - start.x, turn.z - start.z)
        b = (after.x - turn.x, after.z - turn.z)
        cosine = (a[0] * b[0] + a[1] * b[1]) / (math.hypot(*a) * math.hypot(*b))
        self.assertAlmostEqual(math.degrees(math.acos(cosine)), 45)
        self.assertLess(a[0] * b[1] - a[1] * b[0], 0)  # 양수 비율은 오른쪽으로 꺾인다

    def test_unit_of_length_scales_track_positions(self):
        route = self.load('With Options\n.UnitOfLength 1000;1\nWith Track\n0,.Pitch 0\n1:50,.Curve 500\n1:100,.Pitch 0\n')
        self.assertEqual(route.route_data.TrackPosition, 1100)
        self.assertEqual(route.route_data.Blocks[42].CurrentTrackState.CurveRadius, 500)
        self.assertEqual(route.route_data.Blocks[41].CurrentTrackState.CurveRadius, 0)

    def test_rw_keeps_other_sections(self):
        route = self.load('[Object]\nRail(0)=rail.csv\n[Railway]\n0@Pitch(5)\n100@Pitch(0)\n', 'route.rw')
        self.assertIn(0, route.route_data.Structure.RailObjects)
        self.assertEqual(route.route_data.Blocks[1].Pitch, 0.005)

    def test_rw_with_bvets_hacks(self):
        route = self.load('[Railway]\nOptions.EnableBveTsHacks(1)@0@Pitch(5)\n100@Pitch(0) 100\n', 'route.rw')
        self.assertEqual(route.route_data.Blocks[1].Pitch, 0.005)

    def test_command_splitting(self):
        from Plugins.RouteCsvRw.Plugin import Plugin
        from Plugins.RouteCsvRw.Structures.Expression import Expression
        self.load('With Track\n0,.Pitch 0\n')
        options = Plugin.CurrentOptions
        self.addCleanup(setattr, options, 'EnableBveTsHacks', options.EnableBveTsHacks)
        options.EnableBveTsHacks = True
        cases = [
            ('Pitch(5)', True, 'Track', ('Pitch', '5')),
            ('Pitch(5) 100', True, 'Track', ('Pitch', '5')),
            ('Curve (500;50)', False, 'Track', ('Curve', '500;50')),
            ('Track.Pitch 5', False, '', ('Track.Pitch', '5')),
            ('.RailType(1) 2', False, '', ('.RailType(1)', '2')),
            ('.Rail(0).Load(kcr(2009)/rail/c0.csv)', False, '', ('.Rail(0).Load', 'kcr(2009)/rail/c0.csv')),
            ('.Rail(0) a.csv', False, '', ('.Rail(0)', 'a.csv')),
            ('.Marker(a(1).png;50)', False, '', ('.Marker', 'a(1).png;50')),
            ('Structure. Rail(0) a.csv', False, '', ('Structure.Rail(0)', 'a.csv')),
        ]
        for text, is_rw, section, expected in cases:
            with self.subTest(text=text):
                expression = Expression('', text, 1, 1, 0)
                self.assertEqual(expression.separate_commands_and_arguments(None, True, is_rw, section), expected)

    def test_nan_is_not_a_position(self):
        route = self.load('With Track\n100,.Pitch 5\nnan,.Pitch 7\n150,.Pitch 0\n')
        self.assertEqual(route.route_data.Blocks[4].Pitch, 0.007)

    def test_time_format(self):
        cases = {'10.3015': 37815, '10.30': 37800, '10:3015': 37815, '10.30.15': 37815, '10': 36000,
                 '9.5': 9 * 3600 + 300}
        for text, seconds in cases.items():
            self.assertEqual(Parser4.try_parse_time(text), (True, seconds), text)
        for text in ('', 'abc', '10.', '10.xx'):
            self.assertFalse(Parser4.try_parse_time(text)[0], text)

    def test_station_arguments(self):
        station = self.load('With Track\n0,.Sta A;10.3015;;;L\n25,.Sta B;;;;R;1;;;2;50\n100,.Pitch 0\n').Stations
        self.assertEqual((station[0].OpenLeftDoors, station[0].OpenRightDoors), (True, False))
        self.assertEqual(station[0].ArrivalTime, 37815)
        self.assertEqual((station[1].OpenLeftDoors, station[1].OpenRightDoors), (False, True))
        self.assertTrue(station[1].ForceStopSignal)
        self.assertEqual(station[1].StopTime, 5)
        self.assertAlmostEqual(station[1].PassengerRatio, 0.5)

    def test_rail_cant_is_millimetres(self):
        route = self.load('With Structure\n.Rail(0) rail.csv\nWith Track\n0,.Rail 1;4;0;0;100\n50,.Pitch 0\n')
        self.assertAlmostEqual(route.route_data.Blocks[0].Rails[1].CurveCant, 0.1)

    def test_side_rail_basis_is_normalized(self):
        route = self.load('With Track\n0,.Pitch 100,.Rail 1;4;0;0\n50,.Pitch 0\n')
        side = route.Tracks[1].Elements[0].WorldSide
        self.assertAlmostEqual(math.hypot(side.x, side.z), 1)

    def test_vb6_numbers(self):
        parse = NumberFormats.try_parse_double_vb6
        self.assertEqual(parse('100m'), (True, 100))
        self.assertEqual(parse('\u20135'), (True, -5))
        self.assertEqual(parse('1:50', [1000, 1]), (True, 1050))
        for text in ('', 'abc', 'inf', 'nan'):
            self.assertFalse(parse(text)[0], text)

    def test_unused_track_elements_are_removed(self):
        route = self.load('With Track\n0,.Pitch 0\n100,.Pitch 0\n')
        self.assertEqual(len(route.Tracks[0].Elements), len(route.route_data.Blocks))


if __name__ == '__main__':
    unittest.main()
