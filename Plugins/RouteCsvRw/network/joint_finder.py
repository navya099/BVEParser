"""두 루트가 같은 자리를 그린 곳을 찾는다. 루트 결합 창에서 접속점 후보로 보여 준다.

루트마다 원점과 방향이 다르므로 좌표는 비교할 수 없다. 대신 선로를 가로지르는 단면에서 선로 사이의 간격을
비교한다. 분기기나 역 구내처럼 선로가 셋 이상인 곳의 간격은 자리마다 달라 지문 역할을 한다.
측점은 두 루트에서 같은 비율로 늘거나(같은 방향) 줄므로(반대 방향) 측점 차이가 같은 지문끼리 표를 모은다.
"""
import math
from dataclasses import dataclass

import numpy as np

_REACH = 60.0  # m. 지문에 넣을 옆 선로까지의 거리
_NEIGHBOURS = 3  # 기준 선로의 양쪽에서 지문에 넣을 선로 수
_BIN = 0.3  # m. 간격을 묶는 단위
_SAME = 0.2  # m. 같은 선로로 보는 간격 차이
_SAME_LOOSE = 0.4  # m. 같은 자리로 짐작되는 곳에서 허용하는 간격 차이
_SAME_HEIGHT = 0.5  # m
_HINT_REACH, _HINT_WINDOW = 20, 40  # 블록. 같은 이름의 역 둘레에서 측점을 밀어 볼 거리와 맞춰 볼 거리
_HINT_MATCH = 0.35  # 그 둘레에서 맞아야 하는 선로의 비율
_COMMON = 30000  # 이보다 흔한 지문 쌍은 자리를 가려내지 못한다
_LAGS, _NODES = 30, 24  # 자세히 비교할 측점 차이와, 그마다의 노드 수
_REFINE = 6  # 블록. 앞뒤로 다시 맞춰 볼 범위
_WINDOW = 32  # 블록. 굽은 모양을 비교할 거리
_BEND = 0.003  # rad. 방위각이 이 안에서 같으면 같은 모양으로 본다
_MERGED = 0.05  # m. 한 단면에서 겹쳐 있는 선로


@dataclass(frozen=True)
class Joint:
    """앞 루트의 측점 a 와 뒤 루트의 측점 b 가 같은 자리다."""
    a: float
    b: float
    opposite: bool  # 두 루트의 측점이 반대 방향으로 늘어난다
    rails: tuple  # ((앞 레일, 뒤 레일), ...) 왼쪽부터 앞 루트의 측점 방향 기준
    matched: int  # 자리가 맞는 선로 수
    total: int  # 두 단면 중 선로가 적은 쪽의 선로 수
    error: float  # m. 맞는 선로의 평균 어긋남
    score: float


class Sections:
    """루트의 노드별 단면. 겹친 선로는 하나로 본다."""

    def __init__(self, network, heading):
        """heading: 0번 레일의 블록별 방위각 (ForwardGeometry.normal)"""
        self.network = network
        # 레일마다 블록을 지나는 방위각
        self.heading = np.where(network.active, heading[:, None] - np.arctan(network.slope), np.nan)
        self.nodes = [self._section(i) for i in range(len(network.active))]

    def _section(self, i):
        """x 순으로 정렬한 [(x, y)] 와 그 자리의 레일 번호들"""
        n = self.network
        points = []
        for active, place in ((n.active[i], n.leave[i]), (n.active[i - 1] if i else None, n.arrive[i])):
            if active is None:
                continue
            for j in np.flatnonzero(active):
                x, y = place[j]
                if n.keys[j] < 200 and x == x and abs(x) < 1000.0:
                    points.append((float(x), float(y), n.keys[j]))
        points.sort()
        places, rails = [], []
        for x, y, key in points:
            for k in range(len(places) - 1, -1, -1):
                if x - places[k][0] > _MERGED:
                    k = -1
                    break
                if abs(y - places[k][1]) <= _MERGED:
                    break
            else:
                k = -1
            if k >= 0:
                if key not in rails[k]:
                    rails[k].append(key)
            else:
                places.append((x, y))
                rails.append([key])
        return np.array(places).reshape(-1, 2), rails

    def prints(self, sign):
        """(노드, 간격1, 간격2). 기준 선로와 가까운 두 선로의 간격. sign -1 이면 뒤집어 본다."""
        nodes, first, second = [], [], []
        for i, (places, _) in enumerate(self.nodes):
            count = len(places)
            if count < 3:
                continue
            x = np.sort(places[:, 0] * sign)
            for r in range(count):
                near = [k for k in range(max(0, r - _NEIGHBOURS), min(count, r + _NEIGHBOURS + 1))
                        if k != r and 0.5 < abs(x[k] - x[r]) < _REACH]
                for a in range(len(near)):
                    for b in range(a + 1, len(near)):
                        nodes.append(i)
                        first.append(x[near[a]] - x[r])
                        second.append(x[near[b]] - x[r])
        return np.array(nodes, int), np.array(first), np.array(second)


def find_joints(a: Sections, b: Sections, limit: int = 8, hints=()) -> list[Joint]:
    """같은 자리의 후보를 그럴듯한 순서로

    hints: 같은 역으로 보이는 (앞 루트의 측점, 뒤 루트의 측점)"""
    found = []
    for hint in hints:
        # 승강장은 뒤집어도 비슷하게 맞으므로 더 잘 맞는 방향만 남긴다
        both = [joint for sign in (1, -1) for joint in _near_hint(a, b, sign, *hint)]
        found += sorted(both, key=lambda joint: -joint.score)[:1]
    for sign in (1, -1):
        for lag, nodes in _lags(a, b, sign):
            found += _on_lag(a, b, sign, lag, nodes)
    found.sort(key=lambda joint: -joint.score)
    result = []
    for joint in found:
        # 같은 곳을 조금 달리 맞춘 것은 가장 좋은 하나만 남긴다
        if not any(abs(joint.a - other.a) < 400.0 and abs(joint.b - other.b) < 400.0 for other in result):
            result.append(joint)
        if len(result) == limit:
            break
    return result


def joint_at(a: Sections, b: Sections, position_a: float, position_b: float, opposite: bool) -> Joint:
    """지정한 두 측점을 같은 자리로 보았을 때의 접속점"""
    sign = -1 if opposite else 1
    i, j = a.network.node(position_a), b.network.node(position_b)
    fit = _fit(a.nodes[i], b.nodes[j], sign, least=2, same=_SAME_LOOSE)
    if fit is None:
        return Joint(position_a, position_b, opposite, ((0, 0),), 1, min(len(a.nodes[i][0]), len(b.nodes[j][0])), 0.0, 0.0)
    rails, matched, total, error, score = fit
    return Joint(position_a, position_b, opposite, rails, matched, total, error, score)


def _near_hint(a, b, sign, position_a, position_b) -> list[Joint]:
    """같은 이름의 역 둘레 전체가 가장 잘 맞는 측점 차이의 접속점 (없으면 빈 목록)

    손으로 따로 그린 루트는 간격이 수십 cm 씩 달라 단면 하나로는 알 수 없지만, 둘레를 함께 보면 드러난다."""
    center = a.network.node(position_a)
    base = b.network.node(position_b) - sign * center
    nodes = range(max(0, center - _HINT_WINDOW), min(len(a.nodes), center + _HINT_WINDOW + 1))

    def fits(lag, step):
        return [(i, _fit(a.nodes[i], b.nodes[sign * i + lag], sign, same=_SAME_LOOSE)) for i in nodes[::step]
                if 0 <= sign * i + lag < len(b.nodes) and min(len(a.nodes[i][0]), len(b.nodes[sign * i + lag][0])) >= 3]

    def ratio(found):
        return sum(fit[1] / fit[2] for _, fit in found if fit) / len(found) if len(found) >= 6 else 0.0

    lags = range(base - _HINT_REACH, base + _HINT_REACH + 1)
    rough = sorted(lags, key=lambda lag: -ratio(fits(lag, 4)))[:4]
    close = {lag: fits(lag, 1) for lag in rough}
    lag = max(rough, key=lambda lag: ratio(close[lag]))
    good = [(i, fit) for i, fit in close[lag] if fit]
    if ratio(close[lag]) < _HINT_MATCH or not good:
        return []
    i, (rails, matched, total, error, _) = max(good, key=lambda item: item[1][-1])
    return [Joint(a.network.position(i), b.network.position(sign * i + lag), sign < 0, rails, matched, total, error,
                  10.0 * ratio(close[lag]))]


def _lags(a, b, sign):
    """[(측점 차이, 지문이 맞는 앞 루트의 노드들)]. 같은 지문이 많이 모이는 순서. 노드 j = sign * i + lag"""
    ia, a1, a2 = a.prints(1)
    ib, b1, b2 = b.prints(sign)
    if not len(ia) or not len(ib):
        return []

    def code(u, v):
        return (np.floor(u / _BIN).astype(np.int64) + 5000) * 10000 + np.floor(v / _BIN).astype(np.int64) + 5000

    keys = code(a1, a2)
    order = np.argsort(keys, kind='stable')
    keys, ia = keys[order], ia[order]
    lags, weights, places = [], [], []
    # 묶음의 경계에 걸친 값도 만나도록 뒤 루트는 반 칸씩 흔들어 본다
    for du in (-_BIN / 2.0, _BIN / 2.0):
        for dv in (-_BIN / 2.0, _BIN / 2.0):
            wanted = code(b1 + du, b2 + dv)
            unique, inverse, counts = np.unique(wanted, return_inverse=True, return_counts=True)
            low, high = np.searchsorted(keys, unique), np.searchsorted(keys, unique, side='right')
            pairs = counts * (high - low)
            low, high, pairs = low[inverse], high[inverse], pairs[inverse]
            use = np.flatnonzero((high > low) & (pairs <= _COMMON))
            size = high[use] - low[use]
            if not len(use):
                continue
            # low[j]..high[j] 를 한 줄로 편다
            at = np.arange(size.sum()) - np.repeat(np.cumsum(size) - size, size) + np.repeat(low[use], size)
            lags.append(np.repeat(ib[use], size) - sign * ia[at])
            weights.append(np.repeat(1.0 / np.sqrt(pairs[use]), size))
            places.append(ia[at])
    if not lags:
        return []
    lags, weights, places = map(np.concatenate, (lags, weights, places))
    base = int(lags.min())
    votes = np.bincount(lags - base, weights)
    result = []
    for k in np.argsort(-votes)[:_LAGS]:
        if votes[k] > 0.0:
            here = lags == k + base
            strength = np.bincount(places[here], weights[here])
            top = np.argsort(-strength)[:_NODES]
            result.append((int(k) + base, [int(i) for i in top if strength[i] > 0.0]))
    return result


def _on_lag(a, b, sign, lag, nodes):
    """그 측점 차이에서 가장 잘 맞는 자리들"""
    results = []
    for i in nodes:
        j = sign * i + lag
        fit = _fit(a.nodes[i], b.nodes[j], sign)
        if fit is not None:
            results.append((i, j, *fit))
    results.sort(key=lambda r: -r[-1])
    kept = []
    for r in results:
        if all(abs(r[0] - other[0]) > 16 for other in kept):
            kept.append(r)
        if len(kept) == 4:
            break
    joints = []
    for i, j, *_ in kept:
        # 승강장처럼 나란한 곳은 몇 블록 밀어도 간격이 같으므로, 둘레까지 가장 잘 맞는 차이로 다듬는다
        best = None
        for shift in sorted(range(-_REFINE, _REFINE + 1), key=abs):
            if 0 <= j + shift < len(b.nodes):
                fit = _fit(a.nodes[i], b.nodes[j + shift], sign)
                if fit is not None:
                    score = fit[-1] * _support(a, b, sign, lag + shift, i, fit[0])
                    if best is None or score > best[0] * 1.001:
                        best = score, j + shift, fit
        if best is not None:
            score, k, (rails, matched, total, error, _) = best
            joints.append(Joint(a.network.position(i), b.network.position(k), sign < 0, rails, matched, total,
                                error, float(score)))
    return joints


def _support(a, b, sign, lag, i, rails):
    """둘레의 단면과 선로의 굽은 모양도 맞는 정도. 앞뒤로 어긋난 것은 분기기와 곡선에서 드러난다."""
    ratios = []
    for step in (-16, -12, -8, -6, -4, -2, 2, 4, 6, 8, 12, 16):
        n, m = i + step, sign * (i + step) + lag
        if 0 < n < len(a.nodes) - 1 and 0 < m < len(b.nodes) - 1:
            if min(len(a.nodes[n][0]), len(b.nodes[m][0])) >= 3:
                fit = _fit(a.nodes[n], b.nodes[m], sign)
                ratios.append(fit[1] / fit[2] if fit else 0.0)
    sections = 0.4 + 0.6 * float(np.mean(ratios)) if ratios else 0.6
    # 같은 선로라면 두 루트의 방위각 차이가 일정하다
    low, high = max(0, i - _WINDOW), min(len(a.heading) - 1, i + _WINDOW)
    n = np.arange(low, high)
    m = sign * n + lag - (1 if sign < 0 else 0)
    inside = (m >= 0) & (m < len(b.heading))
    n, m = n[inside], m[inside]
    alike = []
    for ka, kb in rails:
        apart = a.heading[n, a.network.index[ka]] - b.heading[m, b.network.index[kb]]
        laid = ~np.isnan(apart)
        close = laid & (np.abs(n - i) <= 6)
        if laid.sum() >= 8 and close.any():
            apart = np.abs(apart - np.median(apart[close]))
            alike.append(float((apart[laid] <= _BEND).mean()) * min(1.0, laid.sum() / _WINDOW))
    if not alike:
        return sections * 0.2
    # 끝에서 갈라지는 선로가 섞이므로 잘 맞는 절반만 본다
    alike = sorted(alike)[len(alike) // 2:]
    return sections * (0.2 + 0.8 * float(np.mean(alike)) ** 2)


def _fit(section_a, section_b, sign, least=3, same=_SAME):
    """두 단면을 옆으로 밀어 가장 많은 선로가 겹치게 한다."""
    (p, rails_a), (q, rails_b) = section_a, section_b
    qx = q[:, 0] * sign
    best = None
    # 옆으로 미는 거리: 두 단면의 선로 쌍이 가장 많이 몰리는 값 몇 개만 본다
    apart = np.sort((p[:, 0][:, None] - qx[None, :]).ravel())
    crowd = np.searchsorted(apart, apart + same, side='right') - np.arange(len(apart))
    for start in np.argsort(-crowd, kind='stable')[:4]:
        shift = float(np.median(apart[start:start + crowd[start]]))
        dx = np.abs(p[:, 0][:, None] - (qx + shift)[None, :])
        rise = p[:, 1][:, None] - q[:, 1][None, :]
        level = float(np.median(rise[dx <= same])) if (dx <= same).any() else 0.0
        near = np.where(np.abs(rise - level) <= _SAME_HEIGHT, dx, np.inf)
        pick = near.argmin(axis=1)
        error = near[np.arange(len(p)), pick]
        hits = [h for h in np.flatnonzero(error <= same) if near[:, pick[h]].argmin() == h]
        if len(hits) >= least and (best is None or (len(hits), -error[hits].mean()) > best[:2]):
            best = (len(hits), -float(error[hits].mean()), hits, pick)
    if best is None:
        return None
    matched, error, hits, pick = best
    pairs = tuple((ka, kb) for h in hits for ka in rails_a[h] for kb in rails_b[pick[h]])
    # 같은 간격이 되풀이되는 구내는 우연히도 맞으므로 간격이 얼마나 제각각인지를 센다
    gaps = np.diff(np.sort(p[hits, 0]))
    distinct = len(set(np.round(gaps / _BIN).astype(int).tolist()))
    total = min(len(p), len(q))
    score = (matched - 1 + distinct) * (matched / total) / (1.0 + (error / 0.07) ** 2)
    return pairs, matched, total, -error, float(score)
