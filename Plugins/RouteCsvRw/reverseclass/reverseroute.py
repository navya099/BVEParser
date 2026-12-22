from Plugins.RouteCsvRw.RouteData import RouteData
from Plugins.RouteCsvRw.reverseclass.alignment_reverse import AlignmentReverse
from Plugins.RouteCsvRw.reverseclass.context import ReverseContext
from Plugins.RouteCsvRw.reverseclass.create_route import CreateRouteFILE
from Plugins.RouteCsvRw.reverseclass.object_reverse import ObjectReverse
from Plugins.RouteCsvRw.reverseclass.rail_reverse import RailReverse
from Plugins.RouteCsvRw.reverseclass.serialize_data import SerializeRouteData
from Plugins.RouteCsvRw.reverseclass.signal_reverser import SignalReverser
from Plugins.RouteCsvRw.reverseclass.station_reverse import StationReverse
from RouteManager2.CurrentRoute import CurrentRoute
from loggermodule import logger

# 파싱은 하지만 역방향으로 옮기지 않는 블록 데이터
_NOT_CONVERTED = ('Signals', 'Sections', 'Transponders', 'DestinationChanges', 'Cracks', 'BrightnessChanges')


class RouteReverser:
    """정방향으로 적용이 끝난 루트를 역방향 CSV 로 변환. 입력 데이터는 변경하지 않는다."""

    def __init__(self, data: RouteData, current_route: CurrentRoute, object_path: str = ''):
        self.data = data
        self.current_route = current_route
        self.object_path = object_path

    def save(self, file_path: str):
        ctx = ReverseContext(self.data, self.current_route)
        # 같은 측점에서는 이 순서대로 적힌다. 레일이 먼저 있어야 레일 기준 명령이 유효하다.
        for reverser in (AlignmentReverse, RailReverse, StationReverse, SignalReverser, ObjectReverse):
            reverser.reverse(ctx)
        for name in _NOT_CONVERTED:
            count = sum(len(getattr(block, name, None) or []) for block in self.data.Blocks)
            if count:
                logger.warning(f'역방향 변환 제외: {name} {count}개')
        CreateRouteFILE.save_csv(SerializeRouteData.header_lines(ctx, self.object_path),
                                 ctx.commands, file_path)
        logger.info(f'역방향 루트 저장: {file_path}')
