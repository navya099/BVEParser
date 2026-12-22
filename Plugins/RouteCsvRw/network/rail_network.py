"""레일 연결망: 어느 측점에서 어느 레일로 옮겨 탈 수 있는지 찾는다.

BVE 루트에는 분기기 정보가 없는 경우가 많다. 대신 두 레일이 같은 측점에서
같은 좌표에 있으면 이어져 있다고 본다(건넘선 레일은 본선 위에서 시작해 옆 선로 위에서 끝난다).
"""
import math
from dataclasses import dataclass

import numpy as np


class PathError(ValueError):
    """요청한 경로로 갈 수 없음. 메시지는 사용자에게 그대로 보여 준다."""


@dataclass(frozen=True)
class PathSegment:
    """노드 start 에서 end 까지 rail 위를 달린다."""
    start: int
    end: int
    rail: int


class RailNetwork:
    MAX_GAP = 0.5  # m. 손으로 입력한 좌표의 오차까지 이어진 것으로 본다
    MAX_SLOPE = 0.2  # 갈아탈 때 두 레일의 방향 차이. 이보다 크면 평면교차로 본다
    GENTLE_SLOPE = 0.13  # 8번 분기기(1/8) 정도. 이보다 급하면 다른 길이 없을 때만 쓴다

    MAX_STATED_GAP = 1.0  # 바로 옮겨 타라고 직접 지정한 지점에서만 허용하는 간격
    MAX_EXTENSION = 300.0  # m. 노선 끝에서 이보다 짧게 비는 레일은 곧게 이어 달린다
    _KEEP_RAIL = 1e-4  # 비용이 비슷하면 지정한 레일을 오래 달린다

    def __init__(self, data):
        self.interval = data.BlockInterval
        self.first = max(0, data.FirstUsedBlock)
        last = math.ceil(data.TrackPosition / self.interval - 0.001)
        self.last = max(self.first, min(last, len(data.Blocks) - 1))
        blocks = data.Blocks[self.first:self.last + 1]
        self.extended = {}  # 레일 -> 노선 끝까지 이어 붙인 구간 [(시작, 끝)]
        self.keys = sorted({key for block in blocks for key in block.Rails} | {0})
        self.index = {key: j for j, key in enumerate(self.keys)}
        shape = (len(blocks), len(self.keys))
        # 구간 i 는 노드 i -> i+1. leave 는 그 구간을 떠나는 좌표, arrive 는 노드에 도착하는 좌표
        self.active = np.zeros(shape, bool)
        self.leave = np.full((*shape, 2), np.nan)
        self.arrive = np.full((*shape, 2), np.nan)
        for i, block in enumerate(blocks):
            for key, rail in block.Rails.items():
                j = self.index[key]
                self.active[i, j] = key == 0 or rail.RailStarted
                if key != 0:
                    self.leave[i, j] = rail.RailStart.x, rail.RailStart.y
                    self.arrive[i, j] = rail.RailEnd.x, rail.RailEnd.y
        self.active[-1] = False
        self.leave[:, self.index[0]] = self.arrive[:, self.index[0]] = 0.0
        # 구간 기울기 (레일이 0번 레일에 대해 벌어지는 정도)
        self.slope = np.zeros(shape)
        self.slope[:-1] = np.nan_to_num((self.arrive[1:, :, 0] - self.leave[:-1, :, 0]) / self.interval)

    def node(self, position: float) -> int:
        """측점에서 가장 가까운 노드 (first 기준 상대 번호)"""
        return int(math.floor(position / self.interval + 0.5)) - self.first

    def position(self, node: int) -> float:
        return (node + self.first) * self.interval

    def gap(self, node: int, source: int, target: int) -> float:
        """source 로 도착해 target 으로 떠날 때 좌표 차이(m). 갈 수 없으면 inf"""
        if source not in self.index or target not in self.index or not 0 < node < len(self.active):
            return math.inf
        a, b = self.index[source], self.index[target]
        if not self.active[node - 1, a] or not self.active[node, b]:
            return math.inf
        return float(np.hypot(*(self.arrive[node, a] - self.leave[node, b])))

    def connections(self, node: int) -> list[tuple[int, int]]:
        """노드에서 옮겨 탈 수 있는 (도착 레일, 출발 레일) 열 번호 쌍"""
        arriving = np.flatnonzero(self.active[node - 1])
        leaving = np.flatnonzero(self.active[node])
        order = leaving[np.argsort(self.leave[node, leaving, 0])]
        xs = self.leave[node, order, 0]
        low = np.searchsorted(xs, self.arrive[node, arriving, 0] - self.MAX_GAP)
        high = np.searchsorted(xs, self.arrive[node, arriving, 0] + self.MAX_GAP, side='right')
        return [(a, b) for a, lo, hi in zip(arriving, low, high) for b in order[lo:hi]
                if a != b and abs(self.arrive[node, a, 1] - self.leave[node, b, 1]) <= self.MAX_GAP
                and abs(self.slope[node - 1, a] - self.slope[node, b]) <= self.MAX_SLOPE]

    def find_path(self, waypoints: dict[float, int]) -> list[PathSegment]:
        """지나야 할 {측점: 레일} 을 모두 지나면서 갈아타는 횟수가 가장 적은 경로"""
        nodes = len(self.active)
        fixed, missing = {}, []
        for position, rail in sorted(waypoints.items()):
            node = self.node(position)
            if not 0 <= node < nodes:
                raise PathError(f'측점 {position:g} 은 노선 범위 {self.position(0):g}~{self.position(nodes - 1):g} 밖입니다.')
            if rail not in self.index:
                raise PathError(f'{rail}번 레일이 노선에 없습니다.')
            segment = min(node, nodes - 2)  # 종점은 바로 앞 구간으로 판단
            if not self.active[segment, self.index[rail]]:
                if not self._extend(segment, rail):
                    missing.append(f'측점 {position:g} 에 {rail}번 레일이 없습니다. ({self._extent(rail, position)})')
                    continue
            if fixed.get(segment, rail) != rail:
                raise PathError(f'측점 {position:g} 에 서로 다른 레일이 지정되었습니다.')
            fixed[segment] = rail
        if missing:
            raise PathError('\n'.join(missing))

        cost = np.where(self.active[0], 0.0, np.inf)
        previous = []
        reached = broken = None
        for i in range(nodes - 1):
            if i:
                came = np.arange(len(self.keys))
                new = np.where(self.active[i - 1] & self.active[i], cost, np.inf)
                # 이어지는 레일이라도 좌표가 끊겨 있으면(.RailEnd 후 재시작) 갈 수 없다
                jump = np.abs(self.arrive[i] - self.leave[i]).max(axis=1) > self.MAX_GAP
                new[jump] = np.inf
                if np.isfinite(cost).any():
                    for a, b in self.connections(i):
                        # 되도록 갈아타지 않고, 갈아탄다면 좌표가 잘 맞는 곳에서
                        sharp = max(0.0, abs(self.slope[i - 1, a] - self.slope[i, b]) - self.GENTLE_SLOPE)
                        price = cost[a] + 1.0 + self.gap(i, self.keys[a], self.keys[b]) + 30.0 * sharp
                        if price < new[b] - 1e-9:
                            new[b], came[b] = price, a
                if i in fixed and reached is not None:
                    # 바로 옮겨 타라고 지정한 곳은 손으로 놓은 레일이 조금 떨어져 있어도 잇는다
                    a, b = self.index[fixed[reached]], self.index[fixed[i]]
                    gap = self.gap(i, fixed[reached], fixed[i])
                    if a != b and gap <= self.MAX_STATED_GAP and \
                            abs(self.slope[i - 1, a] - self.slope[i, b]) <= self.MAX_SLOPE and \
                            cost[a] + 1.0 + gap < new[b] - 1e-9:
                        new[b], came[b] = cost[a] + 1.0 + gap, a
                if reached is not None:
                    new += self._KEEP_RAIL
                    new[self.index[fixed[reached]]] -= self._KEEP_RAIL
                if np.isfinite(cost).any() and not np.isfinite(new).any():
                    rails = [self.keys[j] for j in np.flatnonzero(np.isfinite(cost))]
                    broken = f' 측점 {self.position(i):g} 에서 {", ".join(map(str, rails[:5]))}번 레일이 끊깁니다.'
                cost = new
                previous.append(came)
            if i in fixed:
                j = self.index[fixed[i]]
                if not np.isfinite(cost[j]):
                    start = '시점' if reached is None else f'{self.position(reached):g} 의 {fixed[reached]}번 레일'
                    raise PathError(f'{start}에서 {self.position(i):g} 의 {fixed[i]}번 레일까지 이어진 선로가 없습니다.{broken or ""}')
                keep = cost[j]
                cost = np.full_like(cost, np.inf)
                cost[j] = keep
                reached = i
        if not np.isfinite(cost).any():
            raise PathError(f'지정한 레일에서 종점까지 이어진 선로가 없습니다.{broken or ""}')

        # 비용이 같으면 0번 레일을 우선한다
        j = min(np.flatnonzero(cost <= cost.min() + 1e-9), key=lambda c: self.keys[c])
        rails = [j]
        for came in reversed(previous):
            j = int(came[j])
            rails.append(j)
        rails.reverse()
        path, start = [], 0
        for i in range(1, nodes):
            if i == nodes - 1 or rails[i] != rails[start]:
                path.append(PathSegment(start, i, self.keys[rails[start]]))
                start = i
        return path

    def switches_to_path(self, switches: list[tuple[float, int, int]]) -> list[PathSegment]:
        """[(측점, 도착 레일, 출발 레일)] 순서 그대로의 경로. 이어지지 않으면 오류"""
        path, start, current = [], 0, None
        for position, source, target in sorted(switches, key=lambda s: s[0]):
            node = self.node(position)
            if current is not None and source != current:
                raise PathError(f'측점 {position:g}: {current}번 레일로 달리는 중인데 {source}번에서 갈아타도록 되어 있습니다.')
            gap = self.gap(node, source, target)
            if gap > self.MAX_GAP:
                detail = '두 레일이 이 측점에 함께 있지 않습니다' if math.isinf(gap) else f'{gap:.2f}m 떨어져 있습니다'
                raise PathError(f'측점 {position:g}: {source}번에서 {target}번으로 이어지지 않습니다. {detail}.')
            path.append(PathSegment(start, node, source))
            start, current = node, target
        path.append(PathSegment(start, len(self.active) - 1, 0 if current is None else current))
        for segment in path:
            missing = np.flatnonzero(~self.active[segment.start:segment.end, self.index[segment.rail]])
            if len(missing):
                raise PathError(f'측점 {self.position(segment.start + int(missing[0])):g} 에서 '
                                f'{segment.rail}번 레일이 끊깁니다.')
        return path

    def _extend(self, segment: int, rail: int) -> bool:
        """노선 처음이나 끝에서 레일이 조금 모자라면 끝점의 간격 그대로 노선 끝까지 잇는다."""
        column, last = self.index[rail], len(self.active) - 1
        laid = np.flatnonzero(self.active[:, column])
        if not len(laid):
            return False
        if segment < laid[0]:
            start, end = 0, int(laid[0])
            offset = self.leave[end, column].copy()
        elif segment > laid[-1]:
            start, end = int(laid[-1]) + 1, last
            offset = self.arrive[start, column].copy()
        else:
            return False
        if (end - start) * self.interval > self.MAX_EXTENSION:
            return False
        self.active[start:end, column] = True
        self.leave[start:end, column] = self.arrive[start + 1:end + 1, column] = offset
        if start == 0:
            self.arrive[0, column] = offset
        self.slope[start:end, column] = 0.0
        self.extended.setdefault(rail, []).append((start, end))
        return True

    def _extent(self, rail: int, position: float) -> str:
        active = np.flatnonzero(self.active[:, self.index[rail]])
        if not len(active):
            return '사용되지 않는 레일'
        cuts = np.flatnonzero(np.diff(active) > 1)
        starts, ends = [active[0], *active[cuts + 1]], [*active[cuts], active[-1]]
        spans = [f'{self.position(int(a)):g}~{self.position(int(b) + 1):g}' for a, b in zip(starts, ends)]
        if len(spans) > 4:  # 찾는 측점에서 가까운 구간만
            near = sorted(range(len(spans)), key=lambda k: max(self.position(int(starts[k])) - position,
                                                               position - self.position(int(ends[k]) + 1)))[:4]
            return '가까운 구간: ' + ', '.join(spans[k] for k in sorted(near))
        return '있는 구간: ' + ', '.join(spans)
