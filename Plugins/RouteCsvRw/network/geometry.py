"""레일의 월드 좌표를 연속 함수로 다루고, 임의의 선로를 25m 블록 곡선으로 옮긴다.

t 는 정방향 노드 번호를 실수로 넓힌 값이다(노드 3 과 4 의 중간 = 3.5).
방위각은 x 축에서 z 축 쪽으로 재며, BVE 의 오른쪽 곡선(반경 > 0)에서 줄어든다.
"""
import math

import numpy as np


def side(heading):
    """진행 방향의 오른쪽 단위 벡터 (x, z)"""
    return np.sin(heading), -np.cos(heading)


def wrap(angle):
    return (angle + np.pi) % (2.0 * np.pi) - np.pi


class ForwardGeometry:
    """0번 레일은 원호, 옆 레일은 0번 레일에 대한 간격을 블록마다 선형 보간한 선으로 본다."""

    def __init__(self, data, route, network):
        self.network = network
        self.interval = network.interval
        count = len(network.active)
        elements = route.Tracks[0].Elements[:count]
        blocks = data.Blocks[network.first:network.first + count]
        self.position = np.array([(e.WorldPosition.x, e.WorldPosition.y, e.WorldPosition.z) for e in elements])
        heading = np.unwrap([math.atan2(e.WorldDirection.z, e.WorldDirection.x) for e in elements])
        self.pitch = np.array([b.Pitch for b in blocks])
        radius = np.array([b.CurrentTrackState.CurveRadius for b in blocks])
        self.run = self.interval / np.sqrt(1.0 + self.pitch ** 2)  # 블록의 수평 길이
        self.turn = np.divide(self.run, radius, out=np.zeros(count), where=radius != 0.0)
        self.heading = heading
        # BVE 는 옆 레일을 그 블록 현의 직각 방향으로 배치한다
        self.normal = np.unwrap(heading - self.turn / 2.0)

    def _split(self, t):
        i = np.clip(np.floor(t).astype(int), 0, len(self.run) - 1)
        return i, t - i

    def base(self, t):
        """0번 레일의 (x, y, z)"""
        i, f = self._split(np.asarray(t, float))
        half = self.turn[i] * f / 2.0
        length = self.run[i] * f * np.sinc(half / np.pi)
        angle = self.heading[i] - half
        p = self.position[i]
        return (p[..., 0] + np.cos(angle) * length, p[..., 1] + self.run[i] * f * self.pitch[i],
                p[..., 2] + np.sin(angle) * length)

    def rail(self, column, t, start=None, end=None):
        """레일의 (x, y, z). start~end 밖에서는 끝점의 간격을 유지해 연장한다."""
        t = np.asarray(t, float)
        x, y, z = self.base(t)
        last = len(self.run) - 1
        held = np.clip(t, 0 if start is None else start, last if end is None else end)
        i = np.floor(held).astype(int)
        i = np.minimum(i, (last if end is None else end) - 1)
        f = held - i
        a, b = self.network.leave[i, column], self.network.arrive[i + 1, column]
        dx = a[..., 0] + (b[..., 0] - a[..., 0]) * f
        dy = a[..., 1] + (b[..., 1] - a[..., 1]) * f
        j = np.clip(np.floor(t).astype(int), 0, last - 1)
        g = np.clip(t - j, 0.0, 1.0)
        sx, sz = side(self.normal[j] + (self.normal[j + 1] - self.normal[j]) * g)
        return x + sx * dx, y + dy, z + sz * dx


class PathLine:
    """갈아타는 지점을 포함해 경로 전체를 하나의 선으로 본다."""

    def __init__(self, geometry, path):
        self.geometry = geometry
        network = geometry.network
        self.end = path[-1].end
        self.column = np.zeros(self.end, int)
        for segment in path:
            self.column[segment.start:segment.end] = network.index[segment.rail]

    def _segment(self, t):
        return min(max(int(t), 0), self.end - 1)

    def point(self, t, segment=None):
        """t 의 좌표. segment 를 주면 그 블록의 선을 연장한 좌표"""
        i = self._segment(t) if segment is None else segment
        g, column = self.geometry, self.column[i]
        f = t - i
        half = g.turn[i] * f / 2.0
        length = g.run[i] * f * (math.sin(half) / half if abs(half) > 1e-12 else 1.0)
        angle = g.heading[i] - half
        a, b = g.network.leave[i, column], g.network.arrive[i + 1, column]
        normal = g.normal[i] + (g.normal[i + 1] - g.normal[i]) * f
        dx = a[0] + (b[0] - a[0]) * f
        p = g.position[i]
        return (p[0] + math.cos(angle) * length + math.sin(normal) * dx,
                p[1] + g.run[i] * f * g.pitch[i] + a[1] + (b[1] - a[1]) * f,
                p[2] + math.sin(angle) * length - math.cos(normal) * dx)

    def heading(self, t):
        i = self._segment(t)
        a, b = self.point(t - 0.01, i), self.point(t + 0.01, i)
        return math.atan2(b[2] - a[2], b[0] - a[0])


class SameTrack:
    """0번 레일을 그대로 쓰는 경우. 노드와 곡선, 구배, 꺾임을 바꾸지 않는다."""

    def __init__(self, data, geometry):
        network = geometry.network
        self.count = n = len(network.active) - 1
        blocks = data.Blocks[network.first:network.first + n + 1]
        self.t = np.arange(n + 1.0)
        self.position, self.pitch = geometry.position, geometry.pitch[:n]
        self.radius = np.array([b.CurrentTrackState.CurveRadius for b in blocks[:n]])
        self.turn, self.chord = geometry.turn[:n], geometry.normal[:n]
        self.heading = geometry.heading
        self.bend = np.array([b.Turn for b in blocks])


class FittedTrack:
    """경로를 .Curve / .Pitch 만으로 따라가는 새 0번 레일.

    블록 길이가 고정이라 분기기 꺾임이 블록 중간에 올 수 있다. 앞을 내다보는 최적 제어로
    꺾임을 주변 블록에 나눠, 선로에서 벗어나는 거리와 곡률의 요동을 함께 줄인다.
    """

    _LATERAL = 0.05  # m. 이만큼의 이탈과
    _EXTRA_TURN = 0.02  # rad. 블록당 이만큼의 추가 회전을 같은 비용으로 본다

    def __init__(self, line: PathLine, interval: float, joint: bool = False):
        """joint: 끝에 다른 루트를 잇는다. 마지막 블록을 늘 채우지 않고 끝점에 가까운 노드에서 멈춘다"""
        self.interval = interval
        t = self._plan(line)
        if joint and len(t) > 2 and t[-1] - line.end > 0.5:
            t.pop()
        self._follow(line, t)
        self.t = np.array(t)
        self.count = len(t) - 1  # 블록 수

    def _plan(self, line):
        """새 노드가 놓일 t 목록. 이웃 노드의 거리가 블록 하나가 되게 한다."""
        t, result = 0.0, [0.0]
        here = line.point(0.0)
        while t < line.end - 1e-6:
            step = 1.0
            for _ in range(4):
                there = line.point(t + step)
                distance = math.dist(here, there)
                turn = line.geometry.turn[line._segment(t + step / 2.0)]
                chord = self.interval * (1.0 - turn * turn / 24.0)
                if abs(distance - chord) < 1e-9:
                    break
                step *= chord / distance
            t += step
            here = there
            result.append(t)
        return result

    def _follow(self, line, t):
        L, n = self.interval, len(t) - 1
        points = [line.point(v) for v in t]
        tangent = np.unwrap([line.heading(v) for v in t])
        change = np.diff(tangent)
        chord = np.array([math.atan2(b[2] - a[2], b[0] - a[0]) for a, b in zip(points, points[1:])])
        # 경로의 방향 변화를 그대로 따랐을 때 블록마다 생기는 옆 오차
        drift = L * wrap(tangent[:-1] + change / 2.0 - chord)

        A, B = np.array([[1.0, L], [0.0, 1.0]]), np.array([L / 2.0, 1.0])
        Q, R = np.diag([self._LATERAL ** -2, 0.0]), self._EXTRA_TURN ** -2
        P = Q.copy()
        for _ in range(200):
            K = B @ P @ A / (R + B @ P @ B)
            P = Q + A.T @ P @ (A - np.outer(B, K))
        gain = 1.0 / (R + B @ P @ B)
        closed = (A - np.outer(B, K)).T
        ahead, v = np.zeros(n), np.zeros(2)
        for i in range(n - 1, -1, -1):
            future = P[:, 0] * drift[i] + v
            ahead[i] = gain * (B @ future)
            v = closed @ future

        self.position = np.empty((n + 1, 3))
        self.heading = np.empty(n + 1)
        self.radius, self.pitch, self.turn = np.zeros(n), np.zeros(n), np.zeros(n)
        x, y, z = points[0]
        heading, radius, pitch = float(tangent[0]), 0.0, 0.0
        self.error = np.zeros(n + 1)
        for i in range(n):
            self.position[i], self.heading[i] = (x, y, z), heading
            px, _, pz = points[i]
            # 왼쪽(방위각이 커지는 쪽) 이탈이 +
            error = -(x - px) * math.sin(tangent[i]) + (z - pz) * math.cos(tangent[i])
            self.error[i] = error
            wanted = change[i] - K[0] * error - K[1] * (heading - tangent[i]) - ahead[i]
            rise = points[i + 1][1] - y
            if abs(rise - pitch * L) > 0.002:
                pitch = round(rise / math.sqrt(max(L * L - rise * rise, 1.0)), 6)
            run = L / math.sqrt(1.0 + pitch * pitch)
            # 직전 반경을 유지해도 차이가 없으면 유지해 명령 수를 줄인다
            held = -run / radius if radius else 0.0
            if abs(wanted - held) > 2e-4:
                radius = 0.0 if abs(wanted) < 2e-4 else round(-run / wanted, 3)
            turn = run / radius if radius else 0.0
            length = run * (math.sin(turn / 2.0) / (turn / 2.0) if turn else 1.0)
            angle = heading - turn / 2.0
            self.radius[i], self.pitch[i], self.turn[i] = radius, pitch, turn
            x, y, z = x + math.cos(angle) * length, y + run * pitch, z + math.sin(angle) * length
            heading -= turn
        self.position[n], self.heading[n] = (x, y, z), heading
        self.chord = self.heading[:-1] - self.turn / 2.0
        self.bend = np.zeros(n + 1)
