"""루트 결합 창 검증: 접속점 찾기, 결합 파일로 옮기고 되읽기, 화면 조작."""
import math
import sys
import time
import tkinter as tk
from tkinter import ttk
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_reroute
from RouteLoader import join_routes
from Plugins.RouteCsvRw.network.join_project import JoinProject, Sketch, write_join_file
from Plugins.RouteCsvRw.network.route_join import NO_TIME, JoinError, StationEdit, read_join_file

STEP = 25


def yard(rail, p):
    """실제 측점 p 에서 선로의 자리. 2번은 3000 부근에서 0번과 1번 사이로 벌어지고, 3, 4번은 구내에서만 있다."""
    if rail in (0, 1):
        return 4.3 * rail
    if rail == 2:
        return -4.5 - 3.0 * min(max((p - 2700) / 200, 0), 1) + 2.0 * min(max((p - 3300) / 150, 0), 1)
    if rail == 3:
        return 9.0 + 5.7 * min(max((p - 2600) / 300, 0), 1) if 2600 <= p <= 3500 else None
    return 21.0 - 4.0 * min(max((p - 3000) / 300, 0), 1) if 2800 <= p <= 3700 else None


def route(low, high, stations, opposite=False, zero=0):
    """실제 측점 [low, high] 를 그린 루트. opposite 면 high 에서 거꾸로 그린다."""
    lines = ['With Route', '.Gauge 1435', 'With Structure', '.Rail(0) rail.csv', 'With Track']
    sign, laid = (-1 if opposite else 1), set()
    for own in range(0, high - low + 1, STEP):
        p = high - own if opposite else low + own
        inside = (lambda q: 3100 < q <= 3400) if opposite else (lambda q: 3100 <= q < 3400)
        commands = [f'.Curve {sign * 1500 if inside(p) else 0};0']
        for rail in range(5):
            x = yard(rail, p)
            key = {zero: 0, 0: zero}.get(rail, rail)
            if key == 0:
                continue
            if x is None:
                if key in laid:
                    laid.discard(key)
                    commands.append(f'.RailEnd {key}')
                continue
            laid.add(key)
            commands.append(f'.Rail {key};{sign * (x - yard(zero, p)):.4f};0;0')
        for name, start, stop, calls in stations:
            if own == start:
                commands.append(f'.Sta {name};{"" if calls else "P"}')
            if own == stop:
                commands.append('.Stop 0')
        lines.append(f'{own},' + ','.join(commands))
    return '\n'.join(lines)


class JoinWindowTest(unittest.TestCase):
    setUp = test_reroute.Reroute.setUp

    def sketch(self, name, text):
        (self.routes / f'{name}.csv').write_text(text, encoding='utf-8')
        return Sketch(str(self.routes / f'{name}.csv'))

    def project(self, **options):
        project = JoinProject()
        project.add(self.sketch('a', route(0, 4000, [('가', 100, 300, True), ('나', 3000, 3200, True)])))
        project.add(self.sketch('b', route(2000, 6000, [('나', *options.pop('na', (1000, 1200)), True),
                                                         ('다', 3000, 3200, False)], **options)))
        return project

    def test_finds_overlap(self):
        project = self.project()
        best = project.search(0)[0]
        self.assertFalse(best.opposite)
        self.assertAlmostEqual(best.a - best.b, 2000, delta=STEP)
        project.pick(0, best)
        self.assertEqual(project.links[0].pair, (0, 0))
        self.assertEqual(project.cut_stations(0), [])
        self.assertEqual([[s.name for s in project.stations(i)] for i in (0, 1)].count([]), 0)

    def test_finds_opposite_route_and_direction(self):
        project = self.project(opposite=True, na=(2800, 3000))
        best = project.search(0)[0]
        self.assertTrue(best.opposite)
        self.assertAlmostEqual(best.a + best.b, 6000, delta=STEP)
        project.pick(0, best)
        self.assertEqual([project.reverse(0), project.reverse(1)], [False, True])
        self.assertEqual(project.pieces()[1].reverse, True)

    def test_other_rail_and_frame(self):
        """뒤 루트의 0번이 앞 루트의 1번 선로면 그 선로로 이어진다. 지도에서도 겹친다."""
        project = self.project(zero=1)
        project.choose(0, project.at(0, 3000, 1000, False), (1, 0))
        self.assertIn((0, 1), project.links[0].joint.rails)
        self.assertEqual(project.points(0), {3000: 1})
        angle, dx, dz = project.frames()[1]
        a, b = (leg.sketch for leg in project.legs)
        for p, ra, rb in ((3000, 0, 1), (3000, 3, 3), (3075, 1, 0), (3600, 1, 0)):
            x, z, _ = a.place(p, ra)
            u, v, _ = b.place(p - 2000, rb)
            u, v = u * math.cos(angle) - v * math.sin(angle) + dx, u * math.sin(angle) + v * math.cos(angle) + dz
            # 4.3m 떨어진 선로를 같은 반지름으로 그렸으므로 곡선 300m 뒤에는 그만큼 벌어진다
            self.assertAlmostEqual(math.hypot(x - u, z - v), 300 * 4.3 / 1500 if p > 3400 else 0.0, delta=0.02)

    def test_unreachable_track_is_reported(self):
        project = self.project()
        project.choose(0, project.at(0, 3000, 1000, False), (3, 3))
        with self.assertRaises(ValueError):
            project.pieces()

    def test_cut_station(self):
        project = self.project(na=(700, 1300))
        project.choose(0, project.at(0, 3100, 1100, False))
        self.assertEqual(project.cut_stations(0), ['나'])
        project.choose(0, project.at(0, 3300, 1300, False))
        self.assertEqual(project.cut_stations(0), [])

    def test_station_name_finds_rough_copy(self):
        """따로 그려 간격이 수십 cm 다른 루트도 같은 이름의 역 둘레에서 찾는다."""
        rough = lambda rail, p: None if real(rail, p) is None else real(rail, p) + 0.12 * rail * math.sin(p / 90)
        real = yard
        project = JoinProject()
        project.add(self.sketch('a', route(0, 4000, [('나', 3000, 3200, True)])))
        with mock.patch.object(sys.modules[__name__], 'yard', rough):
            project.add(self.sketch('b', route(2000, 6000, [('나신호소', 1000, 1200, False)])))
        best = project.search(0)[0]
        self.assertFalse(best.opposite)
        self.assertAlmostEqual(best.a - best.b, 2000, delta=STEP)
        self.assertTrue(project.pick_best(0))

    def test_turn_one_and_order(self):
        project = self.project()
        project.search(0)
        self.assertTrue(project.pick_best(0))
        project.turn_one(1)
        self.assertEqual([project.reverse(0), project.reverse(1)], [False, True])
        self.assertTrue(project.links[0].joint is None or project.links[0].joint.opposite)
        project.turn_one(1)
        self.assertEqual([project.reverse(0), project.reverse(1)], [False, False])
        self.assertAlmostEqual(project.links[0].joint.a - project.links[0].joint.b, 2000, delta=STEP)
        # 이미 지나온 쪽에서는 잇지 않는다
        project.add(project.legs[0].sketch)
        start = project.links[0].joint.b
        behind = project.at(1, start - 100, start + 1900, False)
        ahead = project.at(1, start + 100, start + 2100, False)
        self.assertEqual([project.in_order(1, joint) for joint in (behind, ahead)], [False, True])

    def test_join_file_round_trip(self):
        project = self.project()
        project.pick(0, project.search(0)[0])
        project.legs[0].start = 50.0
        station = project.stations(1)[-1]
        project.legs[1].edits[station.name] = StationEdit(0, station.name, '라', None, True, 'R', NO_TIME, 32405.0, 40.0)
        pieces = project.pieces()
        file = self.routes / 'saved.txt'
        write_join_file(pieces, str(file))
        read = read_join_file(str(file))
        sketches = {leg.sketch.file: leg.sketch for leg in project.legs}
        again = JoinProject.load(read, lambda name: sketches[str(Path(name).resolve())]).pieces()
        for a, b in zip(pieces, again):
            self.assertEqual((a.start, a.end or 0, a.path, a.reverse), (b.start, b.end or 0, b.path, b.reverse))
            self.assertEqual([replace(e, line=0) for e in a.stations], [replace(e, line=0) for e in b.stations])
        for source, folder in ((str(file), 'x'), (pieces, 'y')):
            ok, error, _ = join_routes(source, self.base / folder)
            self.assertTrue(ok, error)
        x, y = ((self.base / k / 'route_joined.csv').read_text(encoding='utf-8-sig') for k in 'xy')
        self.assertEqual(x, y)
        self.assertIn('라', x)

    def test_swap_keeps_joint(self):
        project = self.project()
        project.pick(0, project.search(0)[0])
        joint = project.links[0].joint
        project.swap(0)
        self.assertEqual((project.links[0].joint.a, project.links[0].joint.b), (joint.b, joint.a))
        self.assertIn(project.links[0].picked, project.links[0].choices)
        project.remove(0)
        self.assertEqual(project.links, [])
        with self.assertRaises(JoinError):
            project.pieces()

    def test_window(self):
        import JoinWindow
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest('화면이 없습니다.')
        root.withdraw()
        self.addCleanup(root.destroy)
        self.project()  # a.csv, b.csv 를 쓴다
        with mock.patch.object(JoinWindow, 'messagebox') as box:
            window = JoinWindow.JoinWindow(root)

            def settle():
                deadline = time.time() + 60
                root.update()
                while window.busy and time.time() < deadline:
                    root.update()
                    time.sleep(0.01)
                root.update()

            window.add_files([str(self.routes / 'a.csv'), str(self.routes / 'b.csv')])
            settle()
            project = window.project
            self.assertIsNotNone(project.links[0].joint)
            self.assertTrue(window.choice_list.selection())
            self.assertIn('모두 이어졌습니다', window.status.cget('text'))
            # 확대한 지도에서 선로를 눌러 지날 선로를 정한다
            window.map.look_at_joint(0, 200)
            root.update()
            found = window.map.rail_near(window.map.winfo_width() / 2, window.map.winfo_height() / 2)
            self.assertIsNotNone(found)
            window.pick_menu(0, 1000.0, 0).invoke(2)
            self.assertEqual(project.legs[0].points, {1000.0: 0})
            window.pick_menu(0, 1000.0, 0).invoke(3)
            self.assertEqual(project.legs[0].points, {})
            # 이어지지 않는 선로는 거절하고 되돌린다
            window.pick_menu(0, 1000.0, 3).invoke(2)
            self.assertEqual(project.legs[0].points, {})
            self.assertTrue(box.showerror.called)
            before = project.links[0].joint
            window._shift(100)
            self.assertEqual(project.links[0].joint.a, before.a + 100)
            key = window.station_list.get_children()[0]
            window.station_list.selection_set(key)
            window._toggle_station()
            self.assertEqual(project.legs[0].edits['가'].calls, False)
            window._toggle_station()
            self.assertEqual(project.legs[0].edits, {})

            def fill(**values):
                for name, value in values.items():
                    field = window.fields[name]
                    if isinstance(field, ttk.Combobox):
                        field.set(value)
                    else:
                        field.delete(0, 'end')
                        field.insert(0, value)
                window._apply_form()

            fill(doors='왼쪽', arrival='08:30', departure='08.3100', stay='40')
            self.assertEqual(project.legs[0].edits['가'], StationEdit(0, '가', '', None, None, 'L', 30600.0, 30660.0, 40.0))
            self.assertEqual(window.fields['departure'].get(), '08:31:00')
            errors = box.showerror.call_count
            for values in ({'departure': '08:00'}, {'arrival': '여덟 시'}, {'stay': '1'}, {'stop': '999999'}):
                window._fill_form()
                fill(**values)
                errors += 1
                self.assertEqual(box.showerror.call_count, errors, values)
            self.assertEqual(project.legs[0].edits['가'].departure, 30660.0)
            window._fill_form()
            fill(calls='통과')  # 도착 시각은 함께 지운다
            self.assertEqual((project.legs[0].edits['가'].calls, project.legs[0].edits['가'].arrival), (False, None))
            self.assertEqual(box.showerror.call_count, errors)
            window._restore_station()
            self.assertEqual(project.legs[0].edits, {})
            window.end_boxes[0].set('50')
            window._ends_changed()
            window.turn()
            self.assertTrue(project.reverse(0))
            window.turn()
            window.join_to(project.pieces(), str(self.base / 'joined'))
            settle()
            self.assertTrue((self.base / 'joined' / 'route_joined.csv').is_file())
            write_join_file(project.pieces(), str(self.routes / 'w.txt'))
            window.load_file(str(self.routes / 'w.txt'))
            settle()
            self.assertIsNot(window.project, project)
            self.assertEqual(window.project.legs[0].start, 50.0)
            self.assertTrue(window.close())


if __name__ == '__main__':
    unittest.main()
