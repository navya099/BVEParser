"""0번 레일을 다른 레일로 바꾼 루트 데이터를 만든다.

월드 좌표는 그대로 두고, 지정한 경로(PathSegment 목록)가 새 0번 레일이 되도록 모든
데이터를 다시 표현한다. 경로가 k번 레일을 쓰는 동안 원래 0번 레일은 비게 된 k번 자리로 간다.

결과는 RouteReverser 나 ForwardRouteWriter 의 입력이다. BVE 는 레일 간격을 '노드를 떠나는 블록'의
직각 방향으로 잰다. 역방향으로 쓸 때는 뒤집은 뒤의 직각 방향인 직전 블록 기준으로 간격을 계산해 둔다.
"""
import copy
import math
from types import SimpleNamespace

import numpy as np

from OpenBveApi.Math.Vectors.Vector2 import Vector2
from OpenBveApi.Math.Vectors.Vector3 import Vector3
from OpenBveApi.Routes.TrackElement import TrackElement
from Plugins.RouteCsvRw.network.object_shape import turns_onto_itself
from Plugins.RouteCsvRw.Structures.Block import Block
from Plugins.RouteCsvRw.Structures.Route.Crack import Crack
from Plugins.RouteCsvRw.Structures.Route.Form import Form
from Plugins.RouteCsvRw.Structures.Route.FreeObject import FreeObj
from Plugins.RouteCsvRw.Structures.Route.Rail import Rail
from Plugins.RouteCsvRw.network.geometry import FittedTrack, ForwardGeometry, PathLine, SameTrack, side
from loggermodule import logger


class Rerouter:
    _PARALLEL = 0.02  # 0번 레일과 이보다 덜 벌어지는 레일은 0번 레일의 캔트를 이어받는다

    def __init__(self, data, route, network, path, forward=False, joint=False):
        """forward: 정방향 그대로 쓸 데이터. 아니면 뒤집어 쓸 데이터. joint: 끝에 다른 루트를 잇는다"""
        self.forward = forward
        self.data, self.route, self.network, self.path = data, route, network, path
        self.interval = network.interval
        self.old = data.Blocks[network.first:network.first + len(network.active)]
        self.geometry = ForwardGeometry(data, route, network)
        self.same = all(segment.rail == 0 for segment in path)
        self.track = (SameTrack(data, self.geometry) if self.same
                      else FittedTrack(PathLine(self.geometry, path), self.interval, joint))
        # 새 0번 레일이 경로의 끝보다 더 간 거리(m). 모자라면 음수
        self.excess = float(self.track.t[-1] - path[-1].end) * self.interval
        self.count = self.track.count
        self.warnings: list[str] = []
        self.structure = copy.copy(data.Structure)
        self.structure.FreeObjects = copy.copy(data.Structure.FreeObjects)
        self.sections = {}  # 오브젝트 경로 -> .FreeObj 번호
        # 갈아타는 노드의 새 번호와, 새 블록이 속한 경로 구간
        self.bounds = [0] + [self._node(s.start) for s in path[1:]] + [self.count]
        self.segment = np.zeros(self.count + 1, int)
        for index, (a, b) in enumerate(zip(self.bounds, self.bounds[1:])):
            self.segment[a:b] = index
        self.segment[self.count] = len(path) - 1
        # 새 블록의 속성(레일 종류, 벽 등)을 가져올 정방향 블록
        middle = np.interp(np.arange(self.count + 1) + 0.5, np.arange(self.count + 1), self.track.t)
        self.source = [min(max(int(t), path[s].start), path[s].end - 1) for t, s in zip(middle, self.segment)]

    def _across(self, nodes):
        """노드에서 레일 간격을 재는 직각 방향의 기준 방위각"""
        return self.track.chord[np.minimum(nodes, self.count - 1) if self.forward else np.maximum(nodes - 1, 0)]

    # ---- 번호 대응 ----
    def _position(self, t: float) -> float:
        """정방향 노드 좌표 t 에 해당하는 새 측점"""
        return float(np.interp(t, self.track.t, np.arange(self.count + 1))) * self.interval

    def _node(self, t: float) -> int:
        return int(math.floor(self._position(t) / self.interval + 0.5))

    def _moved(self, track_position: float) -> float:
        return round(self._position(track_position / self.interval - self.network.first), 3)

    def _slot(self, key: int, segment: int) -> int:
        """경로 구간에서 정방향 레일 key 가 쓰는 새 번호"""
        rail = self.path[segment].rail
        return 0 if key == rail else rail if key == 0 else key

    # ---- 변환 ----
    def build(self):
        """(RouteData, 경로 정보) 를 돌려준다. 입력은 바꾸지 않는다."""
        self.blocks = [Block(False) for _ in range(self.count + 1)]
        self._alignment()
        self._rails()
        self._attributes()
        self._find_rail_sections()
        self._free_objects()
        self._stations_and_limits()
        data = copy.copy(self.data)
        data.Structure = self.structure
        data.Blocks, data.FirstUsedBlock = self.blocks, 0
        data.TrackPosition = self.count * self.interval
        end = TrackElement()
        x, y, z = map(float, self.track.position[-1])
        end.WorldPosition = Vector3(x, y, z)
        heading = float(self.track.heading[-1])
        end.WorldDirection = Vector3(math.cos(heading), 0.0, math.sin(heading))
        route = SimpleNamespace(Comment=self.route.Comment, Stations=self.stations,
                                Tracks={0: SimpleNamespace(Elements=[end])})
        return data, route

    def _alignment(self):
        track, heights = self.track, np.array([b.Height for b in self.old], float)
        base_y = self.geometry.base(track.t)[1]
        height = np.interp(track.t, np.arange(len(heights)), heights) + track.position[:, 1] - base_y
        for n, block in enumerate(self.blocks):
            state = block.CurrentTrackState
            if n < self.count:
                state.CurveRadius = float(track.radius[n])
                state.CurveCant = self._cant(n)
                block.Pitch = float(track.pitch[n])
            block.Turn = float(track.bend[n])
            block.Height = float(height[n]) if self.same else round(float(height[n]), 3)

    def _cant(self, n: int) -> float:
        """새 0번 레일의 캔트(m). + 는 오른쪽으로 기운다."""
        m, key = self.source[n], self.path[self.segment[n]].rail
        cant = self.old[m].CurrentTrackState.CurveCant
        if self.same:
            return cant
        if key != 0:
            own = self.old[m].Rails[key].CurveCant if key in self.old[m].Rails else 0.0
            parallel = abs(self.network.slope[m, self.network.index[key]]) < self._PARALLEL
            cant = own if own != 0.0 else cant if parallel else 0.0
        if not self.data.SignedCant and cant * self.track.radius[n] <= 0.0:
            return 0.0  # 부호 없는 모드는 곡선 바깥쪽이 높은 캔트만 표현할 수 있다
        return round(float(cant), 5)

    def _rails(self):
        """옆 레일을 끊김 없는 조각으로 나눠 새 노드마다 간격을 다시 잰다."""
        pieces = []
        for column, key in enumerate(self.network.keys):
            for index, segment in enumerate(self.path):
                slot = self._slot(key, index)
                if slot == 0:
                    continue
                active = self.network.active[segment.start:segment.end, column]
                edges = np.flatnonzero(np.diff(np.concatenate(([False], active, [False])).astype(int)))
                for a, b in zip(edges[::2] + segment.start, edges[1::2] + segment.start):
                    jump = np.abs(self.network.arrive[a + 1:b, column] - self.network.leave[a + 1:b, column])
                    cuts = np.flatnonzero(jump.max(axis=1) > 1e-6) + a + 1 if b - a > 1 else []
                    marks = [int(a), *map(int, cuts), int(b)]
                    pieces += [(slot, s, e, column) for s, e in zip(marks, marks[1:])]
        pieces.sort()
        # 경로 구간이 바뀌는 곳에서만 나뉜 같은 레일은 다시 잇는다
        joined = []
        for piece in pieces:
            slot, start, end, column = piece
            if joined and joined[-1][0] == slot and joined[-1][2:] == (start, column) and \
                    np.abs(self.network.arrive[start, column] - self.network.leave[start, column]).max() < 1e-6:
                joined[-1] = (slot, joined[-1][1], end, column)
            else:
                joined.append(piece)
        pieces = joined
        self.lines = {}  # (번호, 새 블록) -> (열, 시작, 끝)
        self.world = {}  # (번호, 새 블록) -> 블록 양 끝의 월드 좌표
        previous, free = None, 0
        for slot, start, end, column in pieces:
            if slot != previous:
                previous, free = slot, 0
            a, b = max(self._node(start), free), self._node(end)
            if end == self.path[-1].end:
                b = self.count  # 노선 끝까지 가는 레일은 새 0번 레일의 끝까지 잇는다
            b = min(max(b, a + 1), self.count)  # 반올림으로 사라지는 한 블록짜리 레일 방지
            if a >= b:
                continue
            free = b
            self._place(slot, column, start, end, a, b)

    def _place(self, slot, column, start, end, a, b):
        nodes = np.arange(a, b + 1)
        q, across = self.track.position[nodes], self._across(nodes)
        t = self._crossing(column, nodes, start, end)
        # 양 끝은 반올림된 노드에 놓이므로 끝점의 간격을 유지해야 이어지는 레일과 만난다
        held = t.copy()
        held[0], held[-1] = start, end
        x, y, z = self._rail_with_offset(column, t, held, start, end)
        right_x, right_z = side(across)
        dx = (x - q[:, 0]) * right_x + (z - q[:, 2]) * right_z
        dy = y - q[:, 1]
        for i, node in ((0, start), (-1, end)):
            anchor = self._anchor(column, node, i == 0, int(nodes[i]))
            if anchor is not None:
                dx[i], dy[i] = anchor
        # 0.5mm 안에서 같으면 원래 숫자를 써서 명령이 불필요하게 늘지 않게 한다
        original = self._offset(column, held, start, end)
        dx, dy = (np.round(np.where(np.abs(v - o) < 5e-4, o, v), 4) for v, o in zip((dx, dy), original.T))
        points = np.column_stack((q[:, 0] + right_x * dx, q[:, 1] + dy, q[:, 2] + right_z * dx))
        for i, n in enumerate(range(a, b)):
            rail = self.blocks[n].Rails.get(slot)
            if rail is None:
                rail = self.blocks[n].Rails[slot] = Rail(2.0, 1.0)
            rail.RailStarted = rail.RailStartRefreshed = True
            rail.RailStart = Vector2(float(dx[i]), float(dy[i]))
            if i == 0 and not rail.RailEnded:
                rail.RailEnd = rail.RailStart.clone()
            following = self.blocks[n + 1].Rails[slot] = Rail(2.0, 1.0)
            following.RailEnded = True
            following.RailEnd = Vector2(float(dx[i + 1]), float(dy[i + 1]))
            following.RailStart = following.RailEnd.clone()
            self.lines[slot, n] = (column, start, end)
            self.world[slot, n] = (points[i], points[i + 1])

    def _crossing(self, column, nodes, start, end):
        """새 노드에서 새 0번 레일에 직각인 평면과 레일이 만나는 t"""
        q, across = self.track.position[nodes], self._across(nodes)
        cos, sin = np.cos(across), np.sin(across)

        def ahead(value):
            x, _, z = self.geometry.rail(column, value, start, end)
            return (x - q[:, 0]) * cos + (z - q[:, 2]) * sin

        t = self.track.t[nodes].copy()
        for _ in range(12):
            here = ahead(t)
            if np.abs(here).max() < 1e-5:
                break
            # 멀리 떨어져 비스듬히 지나는 레일은 t 1 에 수백 m 를 움직이므로 기울기를 직접 잰다
            rate = (ahead(t + 1e-4) - here) / 1e-4
            rate = np.where(np.abs(rate) < 1.0, np.copysign(1.0, rate), rate)
            t -= np.clip(here / rate, -0.5, 0.5)
        return t

    def _anchor(self, column, node, starting, n):
        """레일 끝이 붙어 있는 선로의 새 노드 n 에서의 간격 (분기기). 붙은 선로가 없으면 None

        레일 끝은 블록 경계로 밀리므로, 그 선로가 0번에서 벌어지는 중이면 원래 간격으로는 만나지 못한다.
        """
        network = self.network
        if not 0 < node < len(network.active) - 1:
            return None
        point = (network.leave if starting else network.arrive)[node, column]
        for segment in self.path:
            if segment.start <= node <= segment.end:
                at = network.index[segment.rail]
                position = (network.leave if node < segment.end else network.arrive)[node, at]
                if at != column and np.hypot(*(point - position)) <= network.MAX_GAP:
                    return point - position
        through = network.active[node - 1] & network.active[node]
        through &= np.nan_to_num(np.abs(network.arrive[node] - network.leave[node]).max(axis=1), nan=1.0) < 1e-6
        through[column] = False
        gaps = np.where(through, np.hypot(*(network.leave[node] - point).T), np.inf)
        other = int(np.argmin(gaps))
        if gaps[other] > network.MAX_GAP:
            return None
        nodes = np.array([n])
        low, high = node, node
        while low > 0 and node - low < 3 and network.active[low - 1, other]:
            low -= 1
        while high < len(network.active) - 1 and high - node < 3 and network.active[high, other]:
            high += 1
        t = self._crossing(other, nodes, low, high)
        x, y, z = (float(v[0]) for v in self.geometry.rail(other, t, low, high))
        q = self.track.position[n]
        right_x, right_z = side(float(self._across(n)))
        return np.array([(x - q[0]) * right_x + (z - q[2]) * right_z, y - q[1]]) + point - network.leave[node, other]

    def _rail_with_offset(self, column, t, held, start, end):
        """위치는 t, 0번 레일과의 간격은 held 의 값으로 계산한 레일 좌표"""
        g = self.geometry
        x, y, z = g.rail(column, t, start, end)
        for i in (0, -1):
            offset = (g.network.leave[start] if i == 0 else g.network.arrive[end])[column]
            bx, by, bz = g.base(t[i])
            j = min(max(int(t[i]), 0), len(g.run) - 2)
            normal = g.normal[j] + (g.normal[j + 1] - g.normal[j]) * min(max(t[i] - j, 0.0), 1.0)
            sx, sz = side(normal)
            x[i], y[i], z[i] = bx + sx * offset[0], by + offset[1], bz + sz * offset[0]
        return x, y, z

    def _offset(self, column, t, start, end):
        i = np.clip(np.floor(t).astype(int), start, end - 1)
        a, b = self.network.leave[i, column], self.network.arrive[i + 1, column]
        return a + (b - a) * np.clip(t - i, 0.0, 1.0)[:, None]

    def _laid(self, key: int, segment: int, n: int) -> bool:
        slot = self._slot(key, segment)
        return slot == 0 or (slot, n) in self.lines or (slot, n - 1) in self.lines

    def _attributes(self):
        """레일 번호에 딸린 블록 속성. 새 번호로 바꿔 옮긴다."""
        backgrounds, active = [], 0
        for block in self.old:
            if block.Background >= 0:
                active = block.Background
            backgrounds.append(active)
        rails = self.structure.RailObjects or {}
        empty = next((k for k in rails if self._is_empty(self._object_path(rails, k) or '')), None)
        for n, block in enumerate(self.blocks):
            old, segment = self.old[self.source[n]], self.segment[n]
            block.Rails.setdefault(0, Rail(2.0, 1.0, RailStarted=True))
            block.Background = backgrounds[self.source[n]]
            block.Cycle = old.Cycle
            block.RailType = [0] * (max(max(block.Rails), self.path[segment].rail, len(old.RailType)) + 1)
            for key, rail_type in enumerate(old.RailType):
                slot = self._slot(key, segment)
                block.RailType[slot] = rail_type
                if slot and slot in block.Rails and key and key in old.Rails:
                    block.Rails[slot].CurveCant = old.Rails[key].CurveCant
            rail = self.path[segment].rail
            if empty is not None and any(a <= self.source[n] < b for a, b in self.network.extended.get(rail, ())):
                block.RailType[0] = empty  # 원본에 없는 선로이므로 그리지 않는다
            for name in ('RailWall', 'RailDike'):
                setattr(block, name, {self._slot(key, segment): copy.copy(value)
                                      for key, value in getattr(old, name).items()
                                      if self._laid(key, segment, n)
                                      and self._is_pair(value)})
            for crack in old.Cracks:
                block.Cracks.append(Crack(self._slot(crack.primary_rail, segment),
                                          self._slot(crack.secondary_rail, segment), crack.crack_type))
            block.Forms = [Form(self._slot(f.primary_rail, segment),
                                f.secondary_rail if f.secondary_rail < 0 else self._slot(f.secondary_rail, segment),
                                f.form_type, f.roof_type, f.structure) for f in old.Forms]

    # ---- 단면 오브젝트 ----
    @staticmethod
    def _is_pair(wall) -> bool:
        """좌우 오브젝트가 이름에서 L/R 만 다른 한 쌍인가. 쌍이면 좌우를 바꾸는 것으로 뒤집힌다.

        터널이나 복선 노반처럼 한쪽에 단면 전체를 매단 것은 양쪽이 같은 파일이거나 한쪽이 비어 있어
        좌우를 바꾸면 옆으로 밀리거나 사라진다.
        """
        paths = [Rerouter._object_path(objects, wall.object_type) for objects in (wall.left_objects, wall.right_objects)]
        if None in paths:
            return paths == [None, None]
        for full, short in (('left', 'l'), ('right', 'r'), ('좌', 'l'), ('우', 'r')):
            paths = [path.lower().replace(full, short) for path in paths]
        left, right = paths
        return left != right and len(left) == len(right) and all(
            a == b or (a, b) == ('l', 'r') for a, b in zip(left, right))

    @staticmethod
    def _object_path(objects, index: int):
        obj = (objects or {}).get(index)
        obj = obj[0] if isinstance(obj, (list, tuple)) and obj else obj
        return obj if isinstance(obj, str) and obj else None

    def _free_index(self, path: str) -> int:
        """오브젝트 파일의 .FreeObj 번호. 이미 정의된 번호가 있으면 그대로 쓰고 없으면 뒤에 추가한다."""
        def name(value):
            return value.replace('\\', '/').lower()
        if not self.sections:
            for index in self.structure.FreeObjects:
                defined = self._object_path(self.structure.FreeObjects, index)
                if defined:
                    self.sections.setdefault(name(defined), index)
        if name(path) not in self.sections:
            index = self.sections[name(path)] = max(self.structure.FreeObjects, default=-1) + 1
            self.structure.FreeObjects[index] = path
        return self.sections[name(path)]

    def _find_rail_sections(self):
        """레일 오브젝트 중 돌리면 모양이 달라지는 것(터널, 교량 단면)을 찾아 빈 오브젝트로 바꿔 정의한다.

        레일 번호와 종류는 그대로 두고 그림만 자유 오브젝트로 옮기므로 주행음 설정은 달라지지 않는다.
        """
        self.rail_sections = {}  # 레일 종류 -> 자유 오브젝트로 옮길 파일
        rails = self.structure.RailObjects or {}
        used = {t for block in self.old for key, t in enumerate(block.RailType)
                if key == 0 or (key in block.Rails and block.Rails[key].RailStarted)}
        for index in sorted(used):
            path = self._object_path(rails, index)
            if path and not self._is_empty(path) and not turns_onto_itself(path, self.interval):
                self.rail_sections[index] = path
        if not self.rail_sections:
            return
        empty = next((path for objects in vars(self.structure).values() if isinstance(objects, dict)
                      for path in (self._object_path(objects, index) for index in objects)
                      if path and self._is_empty(path)), None)
        if empty is None:
            self.rail_sections = {}
            self.warnings.append('빈 오브젝트(null.csv)가 정의되어 있지 않아 레일 오브젝트를 .FreeObj 로 옮기지 않았습니다. '
                                 '좌우가 다른 레일 오브젝트는 어긋나 보일 수 있습니다.')
            return
        names = [f"{i}: {path.replace(chr(92), '/').rsplit('/', 1)[-1]}" for i, path in self.rail_sections.items()]
        logger.info('자유 오브젝트로 옮기는 레일 오브젝트: ' + ', '.join(names))
        self.structure.RailObjects = copy.copy(rails)
        for index in self.rail_sections:
            self.structure.RailObjects[index] = empty

    @staticmethod
    def _is_empty(path: str) -> bool:
        return path.replace('\\', '/').rsplit('/', 1)[-1].lower().startswith('null.')

    def _pole_objects(self, old, station) -> list:
        """이 블록에 서는 전주를 [(레일, 자유 오브젝트)] 로 바꾼다."""
        result = []
        for key, pole in old.RailPole.items():
            if not pole.Exists or pole.Interval <= 0.0 or (
                    key and (key not in old.Rails or not old.Rails[key].RailStarted)):
                continue
            ratio = station / pole.Interval
            path = self._object_path((self.structure.Poles or {}).get(pole.Mode), pole.Type)
            if path is None or abs(ratio - math.floor(ratio + 0.5)) > 0.01:
                continue
            # Mode 0 의 Location > 0 은 좌우를 뒤집은 전주다. 자유 오브젝트는 뒤집을 수 없어 돌려서 반대편에 세운다
            yaw = math.pi if pole.Mode == 0 and pole.Location > 0.0 else 0.0
            across = -3.8 * pole.Location if pole.Mode else 0.0
            result.append((key, FreeObj(station, self._free_index(path), Vector2(across, 0.0), yaw)))
        return result

    def _section_objects(self, i: int, old) -> dict:
        """전주와, 뒤집을 수 없는 레일 오브젝트, 벽, 둑을 {레일: [같은 자리의 자유 오브젝트]} 로 바꾼다."""
        result = {}
        station = (i + self.network.first) * self.interval
        for key, pole in self._pole_objects(old, station):
            result.setdefault(key, []).append(pole)
        if i >= len(self.old) - 1:
            return result
        for key, rail_type in enumerate(old.RailType):
            if rail_type in self.rail_sections and (
                    key == 0 or (key in old.Rails and old.Rails[key].RailStarted)):
                result.setdefault(key, []).append(
                    FreeObj(station, self._free_index(self.rail_sections[rail_type]), Vector2(0.0, 0.0), 0.0))
        for walls in (old.RailWall, old.RailDike):
            for key, wall in walls.items():
                if not wall.exists or self._is_pair(wall) or (
                        key and (key not in old.Rails or not old.Rails[key].RailStarted)):
                    continue
                direction, used = int(wall.direction), set()
                for objects, shown in ((wall.left_objects, direction <= 0), (wall.right_objects, direction >= 0)):
                    path = self._object_path(objects, wall.object_type) if shown else None
                    if path is None or path in used:
                        continue
                    used.add(path)
                    result.setdefault(key, []).append(
                        FreeObj(station, self._free_index(path), Vector2(0.0, 0.0), 0.0))
        return result

    # ---- 자유 오브젝트 ----
    def _free_objects(self):
        elements = self.route.Tracks
        self.misplaced, skipped = [], 0
        for i, old in enumerate(self.old):
            station = (i + self.network.first) * self.interval
            for obj in old.GroundFreeObj:
                angle = self.geometry.normal[i]
                along = obj.TrackPosition - station
                right_x, right_z = side(angle)
                p = self.geometry.position[i]
                world = (p[0] + math.cos(angle) * along + right_x * obj.Position.x,
                         p[1] + obj.Position.y - old.Height,
                         p[2] + math.sin(angle) * along + right_z * obj.Position.x)
                self._put_free_object(-1, obj, world, angle, 0.0, i + along / self.interval)
            groups = {key: list(objects or []) for key, objects in old.RailFreeObj.items()}
            for key, objects in self._section_objects(i, old).items():
                groups.setdefault(key, []).extend(objects)
            for key, objects in groups.items():
                if not objects:
                    continue
                if key not in old.Rails or (key and not old.Rails[key].RailStarted):
                    skipped += len(objects)  # OpenBVE 는 레일이 없는 블록의 물체를 그리지 않는다
                    continue
                e = elements[key].Elements[i]
                p, d, s, u = e.WorldPosition, e.WorldDirection, e.WorldSide, e.WorldUp
                if key == 0:
                    # 0번 레일의 물체는 접선이 아니라 블록의 현 방향을 기준으로 놓인다
                    angle = float(self.geometry.normal[i])
                    d = Vector3.get_vector3(Vector2(math.cos(angle), math.sin(angle)), old.Pitch)
                    s = Vector3(math.sin(angle), 0.0, -math.cos(angle))
                    u = Vector3.cross(d, s)
                angle, slope = math.atan2(d.z, d.x), d.y / math.hypot(d.x, d.z)
                for obj in objects:
                    a, b, c = obj.Position.x, obj.Position.y, obj.TrackPosition - station
                    world = (p.x + s.x * a + u.x * b + d.x * c, p.y + s.y * a + u.y * b + d.y * c,
                             p.z + s.z * a + u.z * b + d.z * c)
                    self._put_free_object(key, obj, world, angle, slope, i + c / self.interval)

        if skipped:
            logger.warning(f'레일이 없는 구간에 놓여 정방향에서도 표시되지 않는 .FreeObj {skipped}개를 뺐습니다.')
        if self.misplaced:
            self.warnings.append(f'.FreeObj {len(self.misplaced)}개는 곡선에서 레일과 너무 멀어 최대 '
                                 f'{max(self.misplaced):.1f}m 어긋나게 놓였습니다.')

    def _put_free_object(self, key, obj, world, angle, slope, t):
        """옮긴 뒤 같은 월드 좌표와 자세가 되도록 새 측점, 간격, 회전을 정한다."""
        L = self.interval
        n = min(max(int(self._position(t) / L), 0), self.count - 1)
        best = self._locate(key, world, n)
        if best[0] > 0.01 and key != -1:
            # 곡선 바깥쪽 먼 물체는 이웃 블록 사이의 틈에 들어가 측점을 맞출 수 없다.
            # 꺾인 옆 레일도 블록 길이와 실제 길이가 다르다. 가장 잘 맞는 다른 레일을 기준으로 적는다.
            best = min([best] + [self._locate(key, world, n, slot) for slot in self.blocks[n].Rails], key=lambda c: c[0])
        loss, slot, n, across, up, along, heading, new_slope = best
        if loss > 0.3:
            self.misplaced.append(loss)
        edge = 0.001 * L + 0.001
        position = (n * L + min(max(along, 0.0), L - edge) if self.forward
                    else (n + 1) * L + min(max(along, edge - L), 0.0))
        moved = FreeObj(round(position, 3), obj.Type, Vector2(round(across, 4), round(up, 4)),
                        *self._turned(obj, angle, slope, heading, new_slope))
        if key == -1:
            self.blocks[max(n, 0)].GroundFreeObj.append(moved)
        else:
            self.blocks[max(n, 0)].RailFreeObj.setdefault(slot, []).append(moved)

    @staticmethod
    def _axes(heading, slope):
        """레일 좌표축. 열은 오른쪽, 위, 앞"""
        norm = math.sqrt(1.0 + slope * slope)
        cos, sin = math.cos(heading), math.sin(heading)
        return np.array([[sin, -cos * slope / norm, cos / norm],
                         [0.0, 1.0 / norm, slope / norm],
                         [-cos, -sin * slope / norm, sin / norm]])

    @staticmethod
    def _turned(obj, heading, slope, new_heading, new_slope):
        """기준 레일의 방위각과 기울기가 달라져도 월드 자세가 그대로인 (Yaw, Pitch, Roll)

        기울기 차이를 무시하면 길이 25m 인 비탈면이나 터널은 반대쪽 끝이 몇 m 씩 어긋난다.
        """
        if abs(slope) < 1e-9 and abs(new_slope) < 1e-9 or (
                abs(slope - new_slope) < 1e-9 and abs(heading - new_heading) < 1e-9):
            return obj.Yaw + new_heading - heading, obj.Pitch, obj.Roll
        # OpenBVE 의 Transformation 과 같이 Yaw, Pitch, Roll 순서로 물체의 축을 돌린다
        cy, sy, cp, sp = math.cos(obj.Yaw), math.sin(obj.Yaw), math.cos(obj.Pitch), math.sin(obj.Pitch)
        cr, sr = math.cos(obj.Roll), math.sin(obj.Roll)
        across, ahead = np.array([cy, 0.0, -sy]), np.array([sy * cp, sp, cy * cp])
        up = np.array([-sy * sp, cp, -cy * sp])
        local = np.column_stack((cr * across - sr * up, cr * up + sr * across, ahead))
        m = Rerouter._axes(new_heading, new_slope).T @ Rerouter._axes(heading, slope) @ local
        return (math.atan2(m[0, 2], m[2, 2]), math.asin(min(max(m[1, 2], -1.0), 1.0)),
                math.atan2(-m[1, 0], m[1, 1]))

    def _locate(self, key, world, n, slot=None):
        """물체가 들어갈 (오차, 레일 번호, 블록, 좌우, 상하, 기준 노드에서의 거리, 방위각, 기울기)"""
        L, wanted = self.interval, slot
        edge = 0.001 * L + 0.001
        # 정방향의 기준은 블록 시작이라 0 <= along < L, 역방향은 블록 끝이라 -L < along <= 0.
        # BVE 는 노드 바로 앞 0.001 블록을 다음 블록으로 치므로 그만큼 안쪽까지만 쓴다.
        low, high = (0.0, L - edge) if self.forward else (edge - L, 0.0)
        first, last = (0, self.count) if self.forward else (-1, self.count - 1)
        visited, best = set(), None
        while True:
            slot, base, heading, slope = self._frame(key, n, wanted)
            dx, dy, dz = world[0] - base[0], world[1] - base[1], world[2] - base[2]
            cos, sin = math.cos(heading), math.sin(heading)
            ahead = dx * cos + dz * sin
            across = dx * sin - dz * cos
            if key == -1:
                along, up = ahead, dy + self.blocks[n if self.forward else n + 1].Height
            else:
                norm = math.sqrt(1.0 + slope * slope)
                along, up = (ahead + dy * slope) / norm, (dy - ahead * slope) / norm
            visited.add(n)
            step = 1 if along > high else -1 if along < low else 0
            found = max(along - high, low - along, 0.0), slot, n, across, up, along, heading, slope
            if best is None or found[0] < best[0]:
                best = found
            if not step or n + step in visited or not first <= n + step <= last:
                return best
            n += step

    def _frame(self, key, n, slot=None):
        """(새 레일 번호, 기준 노드의 좌표, 방위각, 기울기). 그 레일이 없는 곳이면 0번 레일 기준"""
        if n < 0:  # 정방향 시점: 뒤집으면 종점 너머 직선 블록
            return min(key, 0), self.track.position[0], self.track.heading[0], 0.0
        if n == self.count:  # 정방향 종점 너머 직선 블록
            return min(key, 0), self.track.position[n], self.track.heading[n], 0.0
        node = n if self.forward else n + 1
        if key == -1:
            return -1, self.track.position[node], self.track.chord[n], 0.0
        if slot is None:
            slot = self._slot(key, self.segment[n])
        if slot and (slot, n) in self.world:
            a, b = self.world[slot, n]
            run = math.hypot(b[0] - a[0], b[2] - a[2])
            return slot, a if self.forward else b, math.atan2(b[2] - a[2], b[0] - a[0]), (b[1] - a[1]) / run
        return 0, self.track.position[node], self.track.chord[n], self.track.pitch[n]

    # ---- 정거장 ----
    def _block_at(self, position):
        return self.blocks[min(max(int(position / self.interval), 0), self.count)]

    def _stations_and_limits(self):
        stops = {}
        for old in self.old:
            for limit in old.Limits:
                moved = copy.copy(limit)
                moved.TrackPosition = self._moved(limit.TrackPosition)
                self._block_at(moved.TrackPosition).Limits.append(moved)
            for stop in old.StopPositions:
                moved = copy.copy(stop)
                moved.TrackPosition = self._moved(stop.TrackPosition)
                self._block_at(moved.TrackPosition).StopPositions.append(moved)
                stops.setdefault(stop.StationIndex, []).append(stop.TrackPosition)
        self.stations, unknown = [], []
        low, high = self.network.position(0), self.network.position(len(self.old) - 1)
        for index, station in enumerate(self.route.Stations):
            moved = copy.copy(station)
            moved.DefaultTrackPosition = self._moved(station.DefaultTrackPosition)
            start = station.DefaultTrackPosition
            sides = self._platform_sides(start, max(stops.get(index, [start])))
            if sides is not None and (station.OpenLeftDoors or station.OpenRightDoors):
                if sides:
                    moved.OpenLeftDoors, moved.OpenRightDoors = 'L' in sides, 'R' in sides
                elif low <= start <= high:
                    unknown.append(str(station.Name))
            self.stations.append(moved)
        if unknown:
            names = ', '.join(unknown[:10]) + (f' 외 {len(unknown) - 10}곳' if len(unknown) > 10 else '')
            self.warnings.append(f'승강장(.Form)을 찾지 못해 문 방향을 그대로 둔 역: {names}. '
                                 '바뀐 선로에서 문이 열리는 쪽을 확인하세요.')
        for message in self.warnings:
            logger.warning(message)

    def _platform_sides(self, start, end):
        """경로가 0번이 아닌 레일을 지나는 역의 승강장 방향. 0번 레일이면 None"""
        first = self.network.first
        a = min(max(int(start / self.interval) - first, 0), len(self.old) - 2)
        b = min(max(int(end / self.interval) - first, a), len(self.old) - 2)
        rails = {segment.rail for segment in self.path if segment.start <= b < segment.end}
        rail = rails.pop()
        if rail == 0:
            return None
        sides = set()
        column = self.network.index[rail]
        for m in range(a, b + 1):
            for form in self.old[m].Forms:
                pair = form.primary_rail, form.secondary_rail
                if rail not in pair:
                    continue
                if pair[0] == rail and pair[1] in (Form.SecondaryRailL, Form.SecondaryRailR):
                    sides.add('L' if pair[1] == Form.SecondaryRailL else 'R')
                    continue
                other = self.network.index.get(pair[0] if pair[1] == rail else pair[1])
                if other is None:
                    continue
                gap = self.network.leave[m, other, 0] - self.network.leave[m, column, 0]
                if gap:
                    sides.add('R' if gap > 0 else 'L')
        return sides
