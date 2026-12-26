"""루트 결합 창이 다루는 내용. 화면과 무관하며 결과는 결합 파일(route_join)과 같은 Piece 목록이다.

사용자는 노선을 달리는 순서대로 고르고, 이웃한 두 노선마다 접속점 후보에서 하나를 고른다. 달리는 방향, 시작과 끝 측점,
주행 선로는 접속점에서 정해진다.
"""
import copy
import math
import os
import re
from dataclasses import dataclass, field

import numpy as np

from Plugins.RouteCsvRw.network.geometry import ForwardGeometry, side
from Plugins.RouteCsvRw.network.joint_finder import Joint, Sections, find_joints, joint_at
from Plugins.RouteCsvRw.network.path_input import read_points
from Plugins.RouteCsvRw.network.rail_network import PathError, PathSegment, RailNetwork
from Plugins.RouteCsvRw.network.route_join import DOORS, NO_TIME, JoinError, Piece, time_text


_DOORS = {(True, False): 'L', (False, True): 'R', (True, True): 'B', (False, False): 'N'}
SURE = 2.0  # 후보의 점수가 이보다 낮으면 우연히 맞았을 수 있다
# m. 후보의 자리가 마땅치 않을 때 접속점을 옮겨 볼 거리
_SLIDES = [d for d in range(-600, 601, 25)]


class Sketch:
    """접속점을 찾고 지도를 그리는 데 필요한 루트 정보. 구조물은 들고 있지 않는다."""

    def __init__(self, file: str, encoding=None, progress=None):
        from RouteLoader import RouteLoader
        self.file = os.path.abspath(file)
        self.title = os.path.basename(os.path.dirname(self.file)) + '/' + os.path.splitext(os.path.basename(self.file))[0]
        loader = RouteLoader(self.file, encoding=encoding)
        try:
            success, error = loader.load(progress)
            if not success:
                raise JoinError(f'{self.title}: {error}')
            data, route = loader.current_route.route_data, loader.current_route
            self.object_path = os.path.normcase(os.path.abspath(loader.object_path))
            self.interval = data.BlockInterval
            self.network = RailNetwork(data)
            self.geometry = ForwardGeometry(data, route, self.network)
            stops = {}
            for block in data.Blocks:
                for stop in block.StopPositions:
                    stops.setdefault(stop.StationIndex, []).append(stop.TrackPosition)
            self.stations = [Station(str(s.Name).strip(), s.DefaultTrackPosition,
                                     max(stops.get(i, [s.DefaultTrackPosition])),
                                     str(s.StopMode).split('.')[-1] not in ('AllPass', '1'),
                                     _DOORS[bool(s.OpenLeftDoors), bool(s.OpenRightDoors)],
                                     *(time if time >= 0.0 else None for time in (s.ArrivalTime, s.DepartureTime)),
                                     s.StopTime)
                             for i, s in enumerate(route.Stations)]
        finally:
            loader.close()
        self.sections = Sections(self.network, self.geometry.normal)
        self.low, self.high = self.network.position(0), self.network.position(len(self.network.active) - 1)
        self._lines()

    def _lines(self):
        """블록마다 레일 선분의 양 끝 (x, z). 레일이 없으면 nan"""
        n, g = self.network, self.geometry
        right_x, right_z = side(g.normal)
        x, z = g.position[:, 0, None], g.position[:, 2, None]
        start = np.stack((x + right_x[:, None] * n.leave[:, :, 0], z + right_z[:, None] * n.leave[:, :, 0]), axis=2)
        end = np.stack((x + right_x[:, None] * n.arrive[:, :, 0], z + right_z[:, None] * n.arrive[:, :, 0]), axis=2)
        self.start = np.where(n.active[:, :, None], start, np.nan)[:-1]
        self.end = np.where(n.active[:-1, :, None], end[1:], np.nan)

    def place(self, position: float, rail: int):
        """(x, z, 측점이 느는 쪽의 방위각)"""
        n = self.network
        node, column = n.node(position), n.index[rail]
        segment = min(max(node, 0), len(self.start) - 1)
        if np.isnan(self.start[segment, column, 0]) and segment:
            segment -= 1
        a, b = self.start[segment, column], self.end[segment, column]
        point = a if segment == node else b
        return float(point[0]), float(point[1]), math.atan2(b[1] - a[1], b[0] - a[0])


@dataclass
class Station:
    name: str
    start: float
    stop: float
    calls: bool
    doors: str = 'B'  # None 이면 결합할 때 승강장을 보고 정한다
    arrival: float = None  # 0시부터의 초
    departure: float = None
    stay: float = 15.0


@dataclass
class Leg:
    """결합에서 한 노선이 맡는 부분"""
    sketch: Sketch
    start: float = None  # 첫 노선에서만 쓴다. 나머지는 접속점에서 정해진다
    end: float = None  # 마지막 노선에서만 쓴다
    points: dict = field(default_factory=dict)  # 사용자가 지정한 {측점: 레일}
    raw_path: str = None  # 측점:레일 로 바꿀 수 없는 주행 선로 (.Switch 파일 등)
    edits: dict = field(default_factory=dict)  # 역 이름 -> StationEdit


@dataclass
class Link:
    """이웃한 두 노선의 접속점"""
    choices: list = None  # 찾은 후보. None 이면 아직 찾지 않았다
    joint: Joint = None
    pair: tuple = None  # (앞 레일, 뒤 레일)
    picked: Joint = None  # joint 를 정할 때 고른 후보
    turned: bool = False  # joint 가 없을 때 두 노선의 측점이 서로 반대로 늘어난다고 볼지

    @property
    def opposite(self):
        return self.joint.opposite if self.joint else self.turned


class JoinProject:
    def __init__(self):
        self.legs: list[Leg] = []
        self.links: list[Link] = []
        self.first_reverse = False
        self.direction_fixed = False  # 사용자가 방향을 정했으면 접속점을 골라도 바꾸지 않는다
        self._found = {}  # (앞 파일, 뒤 파일) -> 후보

    # ---- 노선 ----
    def add(self, sketch: Sketch):
        if self.legs:
            first = self.legs[0].sketch
            if sketch.interval != first.interval:
                raise JoinError(f'블록 길이가 다른 루트는 결합할 수 없습니다. ({first.interval:g}m, {sketch.interval:g}m)')
            if sketch.object_path != first.object_path:
                raise JoinError('같은 Railway 폴더에 있는 루트끼리만 결합할 수 있습니다.')
            self.links.append(Link())
        self.legs.append(Leg(sketch))

    def remove(self, index: int):
        self._reorder([k for k in range(len(self.legs)) if k != index])

    def swap(self, index: int):
        """index 와 그다음 노선의 순서를 바꾼다."""
        order = list(range(len(self.legs)))
        order[index], order[index + 1] = order[index + 1], order[index]
        self._reorder(order)

    def _reorder(self, order):
        kept = {(k, k + 1): link for k, link in enumerate(self.links)}
        reverse = self.reverse(order[0]) if order else False
        self.legs = [self.legs[k] for k in order]
        self.links = [kept.get(pair) or _flipped(kept.get(pair[::-1])) for pair in zip(order, order[1:])]
        self.first_reverse = reverse
        if self.legs:
            for leg in self.legs[1:]:
                leg.start = None
            for leg in self.legs[:-1]:
                leg.end = None

    def reverse(self, index: int) -> bool:
        """이 노선을 측점이 줄어드는 쪽으로 달리는가"""
        flips = sum(1 for link in self.links[:index] if link.opposite)
        return bool(self.first_reverse) ^ bool(flips % 2)

    # ---- 접속점 ----
    def search(self, index: int) -> list[Joint]:
        """index 번째 접속점의 후보. 오래 걸리므로 결과를 기억한다."""
        a, b = self.legs[index].sketch, self.legs[index + 1].sketch
        if (a.file, b.file) not in self._found:
            self._found[a.file, b.file] = find_joints(a.sections, b.sections, hints=_same_stations(a, b))
        self.links[index].choices = self._found[a.file, b.file]
        return self.links[index].choices

    def pick(self, index: int, choice: Joint):
        """찾은 후보로 정한다. 역이 잘리거나 달릴 선로가 이어지지 않는 자리면 가까운 다른 자리로 옮긴다."""
        self.choose(index, choice)
        link, near = self.links[index], {}
        link.picked = choice
        a, b = self.legs[index].sketch, self.legs[index + 1].sketch
        spans = [sorted(self.span(k)) for k in (index, index + 1)]
        # 접속점 쪽 끝은 옮길 수 있고 반대쪽 끝은 움직이지 않는다
        limits = [(low if low != p else sketch.low, high if high != p else sketch.high)
                  for (low, high), p, sketch in zip(spans, (choice.a, choice.b), (a, b))]
        for distance in _SLIDES:
            p, q = choice.a + distance, choice.b + (-distance if choice.opposite else distance)
            if all(low < x < high for x, (low, high) in zip((p, q), limits)):
                near[distance] = joint_at(a.sections, b.sections, p, q, choice.opposite)
        if not near:
            return
        coming, going = self._reach(index, list(near.values()))

        def rank(distance):
            joint = near[distance]
            link.joint = joint
            pair = self._usual_pair(index, joint, coming[joint.a], going[joint.b])
            worse = joint.matched < 0.8 * joint.total or joint.matched < min(3, choice.matched)
            return (worse, pair[0] not in coming[joint.a] or pair[1] not in going[joint.b], len(self.cut_stations(index)),
                    pair[1] != 0, abs(distance), distance), pair

        best = min(near, key=lambda distance: rank(distance)[0])
        link.pair = rank(best)[1]  # link.joint 도 함께 정해진다

    def cut_stations(self, index: int) -> list[str]:
        """접속점에서 잘려 어느 노선에도 온전히 남지 않는 역"""
        joint = self.links[index].joint
        if joint is None:
            return []
        whole, cut = set(), []
        for k, position in ((index, joint.a), (index + 1, joint.b)):
            low, high = sorted(self.span(k))
            for station in self.legs[k].sketch.stations:
                if low <= station.start and station.stop <= high:
                    whole.add(station.name)
                elif station.start < position < station.stop:
                    # 역방향의 역은 정차 위치를 기준으로 다시 놓인다
                    if self.reverse(k) and low <= station.stop <= high:
                        whole.add(station.name)
                    else:
                        cut.append(station.name)
        return [name for name in dict.fromkeys(cut) if name not in whole]

    def choose(self, index: int, joint: Joint, pair: tuple = None):
        link = self.links[index]
        link.joint, link.picked = joint, None
        if not self.direction_fixed:
            self._guess_direction()
        link.pair = pair if pair in joint.rails else self._usual_pair(index, joint)

    def turn(self):
        """모든 노선을 반대 방향으로 달린다."""
        self.first_reverse, self.direction_fixed = not self.first_reverse, True

    def turn_one(self, index: int):
        """이 노선만 반대 방향으로 달린다. 이웃 노선과의 접속점은 방향이 맞는 후보로 다시 고르고, 없으면 비워 둔다."""
        if index == 0:
            self.first_reverse = not self.first_reverse
        self.direction_fixed = True
        around = [k for k in (index - 1, index) if 0 <= k < len(self.links)]
        for k in around:
            self.links[k] = Link(self.links[k].choices, turned=not self.links[k].opposite)
        for k in around:
            self.pick_best(k)

    def in_order(self, index: int, joint: Joint) -> bool:
        """앞에서 정한 접속점을 지난 뒤에 만나는 자리인가"""
        if not index or self.links[index - 1].joint is None:
            return True
        start, _ = self.span(index)
        return joint.a != start and (joint.a < start) == self.reverse(index)

    def pick_best(self, index: int) -> bool:
        """확실한 후보 중에서 순서와 정해 둔 방향에 맞는 첫째로 정한다."""
        link = self.links[index]
        for joint in link.choices or ():
            if joint.score >= SURE and self.in_order(index, joint) and (
                    not self.direction_fixed or joint.opposite == link.opposite):
                self.pick(index, joint)
                return True
        return False

    def _guess_direction(self):
        """짧은 토막만 달리게 되는 노선이 없는 쪽으로 방향을 정한다."""
        def shortest():
            lengths = []
            for index in range(len(self.legs)):
                start, end = self.span(index)
                lengths.append((start - end) if self.reverse(index) else (end - start))
            return min(lengths)

        now = shortest()
        self.first_reverse = not self.first_reverse
        if shortest() <= now:
            self.first_reverse = not self.first_reverse

    def at(self, index: int, a: float, b: float, opposite: bool) -> Joint:
        """사용자가 직접 적은 접속점. 선로가 맞지 않으면 0번끼리 잇는 것으로 본다."""
        first, second = self.legs[index].sketch, self.legs[index + 1].sketch
        for sketch, position in ((first, a), (second, b)):
            if not sketch.low <= position <= sketch.high:
                raise JoinError(f'{sketch.title}: 측점 {position:g} 은 노선 범위 {sketch.low:g}~{sketch.high:g} 밖입니다.')
        return joint_at(first.sections, second.sections, a, b, opposite)

    def shift(self, index: int, distance: float) -> Joint:
        """접속점을 달리는 방향으로 옮긴다. 두 측점이 함께 움직인다."""
        joint = self.links[index].joint
        step = -distance if self.reverse(index) else distance
        moved = self.at(index, joint.a + step, joint.b + (-step if joint.opposite else step), joint.opposite)
        self.choose(index, moved, self.links[index].pair)
        return moved

    def _reach(self, index, joints):
        """접속점마다 (앞 노선에서 달려와 있을 수 있는 레일, 뒤 노선의 본선으로 갈 수 있는 레일)"""
        a, b = self.legs[index], self.legs[index + 1]
        start, _ = self.span(index)
        far = b.sketch.low if self.reverse(index + 1) else b.sketch.high
        return (_reachable(a.sketch.network, start, self._entry(index), {joint.a for joint in joints}),
                _reachable(b.sketch.network, far, 0, {joint.b for joint in joints}))

    def _entry(self, index):
        return self.links[index - 1].pair[1] if index and self.links[index - 1].pair else 0

    def _usual_pair(self, index, joint, coming=None, going=None):
        """앞 노선에서 달려올 수 있고, 뒤 노선의 본선(0번)으로 갈 수 있는 짝"""
        if coming is None:
            coming, going = (found[p] for found, p in zip(self._reach(index, [joint]), (joint.a, joint.b)))
        entry = self._entry(index)
        return min(joint.rails, key=lambda pair: (pair[0] not in coming, pair[1] not in going, pair[1] != 0,
                                                  pair[0] != entry, pair))

    # ---- 결과 ----
    def span(self, index: int) -> tuple:
        """달리는 순서로 (시작 측점, 끝 측점)"""
        leg, reverse = self.legs[index], self.reverse(index)
        low, high = leg.sketch.low, leg.sketch.high
        start = self.links[index - 1].joint.b if index and self.links[index - 1].joint else \
            leg.start if index == 0 and leg.start is not None else high if reverse else low
        last = index == len(self.legs) - 1
        end = self.links[index].joint.a if not last and self.links[index].joint else \
            leg.end if last and leg.end is not None else low if reverse else high
        return start, end

    def points(self, index: int) -> dict:
        """접속점의 레일까지 넣은 {측점: 레일}. 0번으로만 달리면 비어 있다."""
        start, end = self.span(index)
        low, high = min(start, end), max(start, end)
        points = {p: rail for p, rail in self.legs[index].points.items() if low <= p <= high}
        if index and self.links[index - 1].pair:
            points[start] = self.links[index - 1].pair[1]
        if index < len(self.links) and self.links[index].pair:
            points[end] = self.links[index].pair[0]
        if any(points.values()):
            return dict(sorted(points.items()))
        return {}

    def path(self, index: int) -> list[PathSegment]:
        """[(시작 측점, 끝 측점, 레일)] 측점이 작은 쪽부터"""
        start, end = self.span(index)
        if start == end or (start > end) != self.reverse(index):
            raise PathError(f'{self.legs[index].sketch.title}: 접속점의 순서가 달리는 방향과 맞지 않습니다. '
                            f'({start:g} 에서 {end:g})')
        network = _cut(self.legs[index].sketch.network, min(start, end), max(start, end))
        points = self.points(index)
        segments = network.find_path(points) if points else [PathSegment(0, len(network.active) - 1, 0)]
        return [(network.position(s.start), network.position(s.end), s.rail) for s in segments]

    def frames(self) -> list[tuple]:
        """노선마다 첫 노선의 좌표로 옮기는 (회전각, dx, dz). 접속점이 없으면 거기서 끊는다."""
        frames = [(0.0, 0.0, 0.0)] if self.legs else []
        for index, link in enumerate(self.links):
            if link.joint is None or link.pair is None:
                break
            x, z, heading = self.legs[index].sketch.place(link.joint.a, link.pair[0])
            angle, dx, dz = frames[-1]
            cos, sin = math.cos(angle), math.sin(angle)
            x, z, heading = x * cos - z * sin + dx, x * sin + z * cos + dz, heading + angle
            u, v, own = self.legs[index + 1].sketch.place(link.joint.b, link.pair[1])
            angle = heading - own + (math.pi if link.joint.opposite else 0.0)
            cos, sin = math.cos(angle), math.sin(angle)
            frames.append((angle, x - (u * cos - v * sin), z - (u * sin + v * cos)))
        return frames

    def stations(self, index: int) -> list[Station]:
        """달리는 순서로 이 노선에서 지나는 역"""
        start, end = self.span(index)
        low, high = min(start, end), max(start, end)
        # 정방향은 역이 시작하는 자리가, 역방향은 정차 위치가 구간 안에 있어야 남는다
        found = [s for s in self.legs[index].sketch.stations
                 if low <= (s.stop if self.reverse(index) else s.start) <= high]
        return found[::-1] if self.reverse(index) else found

    def plain_station(self, index: int, station: Station, path=()) -> Station:
        """고치지 않고 결합했을 때의 역. path: 이 노선의 path()"""
        shown = copy.copy(station)
        if self.reverse(index):  # 반대로 달리면 좌우가 바뀌고 시각은 옮기지 않는다
            shown.doors = {'L': 'R', 'R': 'L'}.get(station.doors, station.doors)
            shown.arrival = shown.departure = None
        rail = next((rail for low, high, rail in path or () if low <= station.stop <= high), 0)
        if rail:
            shown.doors = None
        return shown

    def edited_station(self, index: int, station: Station, path=()) -> Station:
        """고친 내용까지 넣은 역. 이름은 새 이름이다."""
        shown, edit = self.plain_station(index, station, path), self.legs[index].edits.get(station.name)
        if edit:
            shown.name = edit.new_name or shown.name
            for name in ('stop', 'calls', 'doors', 'arrival', 'departure', 'stay'):
                if getattr(edit, name) is not None:
                    setattr(shown, name, getattr(edit, name))
            shown.arrival, shown.departure = (None if time == NO_TIME else time for time in (shown.arrival, shown.departure))
        if not shown.calls:
            shown.arrival = None
        elif not shown.stay:
            shown.stay = 15.0  # 통과역에 적힌 0초는 정차로 바꾸면 기본값이 된다
        return shown

    def pieces(self) -> list[Piece]:
        if len(self.legs) < 2:
            raise JoinError('노선을 둘 이상 넣으세요.')
        pieces = []
        for index, leg in enumerate(self.legs):
            if index < len(self.links) and self.links[index].joint is None:
                raise JoinError(f'{leg.sketch.title} 과 {self.legs[index + 1].sketch.title} 의 접속점을 고르세요.')
            if leg.raw_path is None:
                self.path(index)  # 달릴 수 없는 경로는 여기서 알린다
            start, end = self.span(index)
            if index == 0 and leg.start is None:
                start = None
            if index == len(self.legs) - 1 and leg.end is None:
                end = None
            points = self.points(index)
            path = leg.raw_path or ','.join(f'{_number(p)}:{rail}' for p, rail in points.items()) or None
            inside = {s.name for s in self.stations(index)}
            pieces.append(Piece(leg.sketch.file, start, end, path, self.reverse(index),
                                [copy.copy(e) for e in leg.edits.values() if e.name in inside]))
        return pieces

    @classmethod
    def load(cls, pieces: list[Piece], sketch) -> 'JoinProject':
        """결합 파일의 내용을 옮긴다. sketch: 파일 이름으로 Sketch 를 주는 함수"""
        project = cls()
        project.first_reverse, project.direction_fixed = pieces[0].reverse, True
        for piece in pieces:
            project.add(sketch(piece.file))
            leg = project.legs[-1]
            points = read_points(piece.path) if piece.path else {}
            leg.points, leg.raw_path = (points or {}), (piece.path if points is None else None)
            leg.edits = {edit.name: copy.copy(edit) for edit in piece.stations}
        project.legs[0].start, project.legs[-1].end = pieces[0].start, pieces[-1].end
        for index, (before, after) in enumerate(zip(pieces, pieces[1:])):
            a, b = project.legs[index], project.legs[index + 1]
            end = before.end if before.end is not None else a.sketch.low if before.reverse else a.sketch.high
            start = after.start if after.start is not None else b.sketch.high if after.reverse else b.sketch.low
            opposite = before.reverse != after.reverse
            joint = project.at(index, end, start, opposite)
            project.links[index].joint = joint
        for index, link in enumerate(project.links):
            pair = tuple(project._rail_at(k, position) for k, position in
                         ((index, link.joint.a), (index + 1, link.joint.b)))
            if pair not in link.joint.rails:
                link.joint = Joint(link.joint.a, link.joint.b, link.joint.opposite, (*link.joint.rails, pair),
                                   link.joint.matched, link.joint.total, link.joint.error, link.joint.score)
            link.pair = pair
        # 접속점의 레일은 Link 가 들고 있으므로 지정 목록에서 뺀다
        for index, leg in enumerate(project.legs):
            ends = project.span(index)
            leg.points = {p: rail for p, rail in leg.points.items()
                          if not (index and p == ends[0] or index < len(project.links) and p == ends[1])}
        return project

    def _rail_at(self, index, position):
        """지정한 주행 선로로 달릴 때 접속점에서 있는 레일"""
        leg = self.legs[index]
        if not leg.points:
            return 0
        if position in leg.points:
            return leg.points[position]
        start, end = self.span(index)
        network = _cut(leg.sketch.network, min(start, end), max(start, end))
        segments = network.find_path(leg.points)
        return segments[0 if position == min(start, end) else -1].rail


def _same_stations(a: Sketch, b: Sketch) -> list[tuple]:
    """이름이 같은 역의 (앞 노선 정차 측점, 뒤 노선 정차 측점)"""
    def plain(name):
        name = re.sub(r'\(.*?\)|\s', '', name)
        return re.sub(r'(신호소|신호장|역)$', '', name) or name

    places = {}
    for station in b.stations:
        places.setdefault(plain(station.name), []).append(station.stop)
    return [(station.stop, stop) for station in a.stations for stop in places.get(plain(station.name), ())
            if a.low <= station.stop <= a.high and b.low <= stop <= b.high]


def _flipped(link) -> Link:
    """두 노선의 순서를 바꾼 접속점"""
    if link is None:
        return Link()

    def flip(joint):
        return Joint(joint.b, joint.a, joint.opposite, tuple((b, a) for a, b in joint.rails), joint.matched,
                     joint.total, joint.error, joint.score)

    choices = link.choices and [flip(joint) for joint in link.choices]
    picked = next((new for new, old in zip(choices or (), link.choices or ()) if old is link.picked), None)
    return Link(choices, link.joint and flip(link.joint), link.pair and link.pair[::-1], picked, link.turned)


def write_join_file(pieces: list[Piece], path: str):
    """read_join_file 로 다시 읽을 수 있는 결합 파일"""
    folder = os.path.dirname(os.path.abspath(path))
    lines = ['; 루트 파일;시작 측점;끝 측점;주행 선로;방향']
    for piece in pieces:
        fields = [_file_name(piece.file, folder), _number(piece.start), _number(piece.end), piece.path or '',
                  '역방향' if piece.reverse else '']
        lines.append(';'.join(fields))
        for edit in piece.stations:
            calls = {True: '정차', False: '통과', None: ''}[edit.calls]
            doors = next((name for name, value in DOORS.items() if value == edit.doors), '')
            times = ['' if time is None else '없음' if time == NO_TIME else time_text(time)
                     for time in (edit.arrival, edit.departure)]
            lines.append(';'.join(('역', edit.name, edit.new_name, _number(edit.stop), calls, doors, *times,
                                   _number(edit.stay))).rstrip(';'))
    with open(path, 'w', encoding='utf-8-sig') as file:
        file.write('\n'.join(lines) + '\n')


def _number(value) -> str:
    return '' if value is None else f'{value:.3f}'.rstrip('0').rstrip('.')


def _file_name(file: str, folder: str) -> str:
    """결합 파일의 폴더나 그 위 폴더를 기준으로 줄인 이름. 찾는 방법은 route_join._find 와 같다."""
    base = folder
    while True:
        try:
            name = os.path.relpath(file, base)
        except ValueError:
            return file
        if not name.startswith('..'):
            return name.replace('/', '\\')
        parent = os.path.dirname(base)
        if parent == base:
            return file
        base = parent


def _cut(network: RailNetwork, low: float, high: float) -> RailNetwork:
    """[low, high] 만 남긴 연결망. 경로 찾기가 끝점의 레일을 늘이더라도 원본은 바뀌지 않는다."""
    a, b = max(network.node(low), 0), min(network.node(high), len(network.active) - 1)
    result = copy.copy(network)
    result.first, result.last = network.first + a, network.first + b
    result.active, result.leave, result.arrive, result.slope = (
        getattr(network, name)[a:b + 1].copy() for name in ('active', 'leave', 'arrive', 'slope'))
    result.active[-1] = False
    result.extended = {}
    return result


def _reachable(network: RailNetwork, start: float, rail: int, ends) -> dict:
    """{끝 측점: start 의 rail 에서 달려 그곳에 있을 수 있는 레일들}. 끝은 모두 start 의 한쪽에 있다."""
    result = {end: {rail} for end in ends}
    first = network.node(start)
    wanted = {}
    for end in ends:
        wanted.setdefault(network.node(end), []).append(end)
    last = max(wanted, key=lambda node: abs(node - first))
    if last == first or rail not in network.index:
        return result
    step = 1 if last > first else -1
    # 노드 n 으로 들어가는 토막
    segment = (lambda n: n - 1) if step > 0 else (lambda n: n)
    here = np.zeros(len(network.keys), bool)
    here[network.index[rail]] = True
    here &= network.active[segment(first + step)]
    node = first + step
    while True:
        for end in wanted.get(node, ()):
            result[end] = {network.keys[j] for j in np.flatnonzero(here)}
        if node == last:
            return result
        before, after = network.active[segment(node)], network.active[segment(node + step)]
        with np.errstate(invalid='ignore'):
            joined = np.abs(network.arrive[node] - network.leave[node]).max(axis=1) <= network.MAX_GAP
        going = here & after & joined
        # 갈아탈 수 있는 곳은 레일이 시작하거나 끝나는 노드뿐이다
        if (before != after).any() or not joined[here].all():
            for p, q in network.connections(node):
                source, target = (p, q) if step > 0 else (q, p)
                if here[source]:
                    going[target] = True
        here = going
        node += step
