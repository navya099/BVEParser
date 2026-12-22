"""루트의 한 구간을 반대 방향으로 달리는 명령으로 적는다. 루트 결합에서 쓴다.

변환은 역방향 루트(reverseclass)와 같고, 머리말은 첫 루트가 될 수 있도록 원본의 열차, 정의를 그대로 둔다.
새 노드를 측점이 작은 쪽, 즉 역방향 열차가 구간을 떠나는 쪽부터 놓으므로 그쪽 접속점은 어긋나지 않는다.
"""
import copy
import math

from Plugins.RouteCsvRw.network.forward_route import ForwardRouteWriter
from Plugins.RouteCsvRw.network.reroute import Rerouter
from Plugins.RouteCsvRw.reverseclass.alignment_reverse import AlignmentReverse
from Plugins.RouteCsvRw.reverseclass.context import ReverseContext
from Plugins.RouteCsvRw.reverseclass.object_reverse import ObjectReverse
from Plugins.RouteCsvRw.reverseclass.rail_reverse import RailReverse
from Plugins.RouteCsvRw.reverseclass.signal_reverser import SignalReverser
from Plugins.RouteCsvRw.reverseclass.station_reverse import StationReverse
from loggermodule import logger

_OUTSIDE = 1e9  # 구간 밖의 역과 정차 위치를 보내 두는 측점


class BackwardRouteWriter(ForwardRouteWriter):
    _DIRECTION = '역방향'

    def render(self, offset: float = 0.0, joint: bool = False):
        """(머리말, {측점: [명령]}). joint: 역방향 열차가 들어오는 쪽에 다른 루트가 있다"""
        self._plan()
        self.rerouter = Rerouter(self.data, self.route, self.network, self.segments, joint=joint)
        data, route = self.rerouter.build()
        self.warnings = self.rerouter.warnings
        self._place_stations(data, route)
        self.ctx = ctx = ReverseContext(data, route)
        self.offset = offset
        for reverser in (AlignmentReverse, RailReverse, StationReverse, SignalReverser, ObjectReverse):
            reverser.reverse(ctx)
        blocks = self.data.Blocks[self.network.first:self.network.last]
        if any(getattr(block, name, None) for block in blocks for name in ('Signals', 'Sections', 'Transponders')):
            self.warnings.append('역방향으로 달리는 구간의 신호와 비콘은 옮기지 않았습니다.')
        track = self.rerouter.track
        header = self._header(self._split_source()[0], track.position[-1], float(track.heading[-1]) + math.pi)
        return header, {round(p + offset, 6) + 0.0: texts for p, texts in ctx.commands.items()
                        if -1e-6 <= p <= ctx.length + 1e-6}

    def _place_stations(self, data, route):
        """구간 밖의 역과 정차 위치는 멀리 보내 render 에서 빠지게 한다. 두면 구간의 끝에 몰린다."""
        low, high = self.network.position(0), self.network.position(len(self.network.active) - 1)

        def place(position):
            return (self.rerouter._moved(position) if low <= position <= high
                    else math.copysign(_OUTSIDE, position - low))

        for block in data.Blocks:
            block.StopPositions = []
        reached = {}
        for block in self.data.Blocks:
            for stop in block.StopPositions:
                moved = copy.copy(stop)
                moved.TrackPosition = place(stop.TrackPosition)
                data.Blocks[0].StopPositions.append(moved)
                reached[stop.StationIndex] = max(reached.get(stop.StationIndex, 0.0), stop.TrackPosition)
        self.skipped_name = None
        for index, (old, station) in enumerate(zip(self.route.Stations, route.Stations)):
            station.DefaultTrackPosition = place(old.DefaultTrackPosition)
            if self.skipped_name is None and max(reached.get(index, 0.0), old.DefaultTrackPosition) > high:
                self.skipped_name = str(old.Name).strip()  # 역방향 열차가 구간에 들기 직전의 역
        logger.info(f'역방향 구간: 측점 {high:g} -> {low:g}')

    def _split_source(self):
        cut = self.skipped_name
        result = super()._split_source()
        self.skipped_name = cut
        return result

    def moved(self, position: float) -> float:
        return super().moved(position) + self.offset
