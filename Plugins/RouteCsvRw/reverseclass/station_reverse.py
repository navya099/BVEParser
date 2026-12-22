from OpenBveApi.Runtime.Route.Station import StationStopMode, StationType
from Plugins.RouteCsvRw.reverseclass.context import ReverseContext, number, plain_text

_STOP_MODES = {StationStopMode.AllPass: 'P', StationStopMode.PlayerPass: 'B', StationStopMode.PlayerStop: 'S'}


class StationReverse:
    """정거장과 정차 위치.

    정방향 .Stop 위치가 역방향 역의 시작(.Sta), 정방향 .Sta 위치가 역방향 정차 위치가 된다.
    시각표는 반대 방향에서 의미가 없으므로 옮기지 않는다.
    """

    @staticmethod
    def reverse(ctx: ReverseContext):
        stops: dict[int, list] = {}
        for block in ctx.data.Blocks:
            for stop in block.StopPositions:
                stops.setdefault(stop.StationIndex, []).append(stop)

        for index in reversed(range(len(ctx.route.Stations))):
            station = ctx.route.Stations[index]
            station_stops = stops.get(index, [])
            start = station.DefaultTrackPosition
            end = max([start] + [stop.TrackPosition for stop in station_stops])
            ctx.add(ctx.mirror(end), StationReverse._station_command(station))
            written = set()
            for stop in station_stops:
                if stop.Cars in written:
                    continue
                written.add(stop.Cars)
                ctx.add(ctx.mirror(start),
                        f'.Stop {-stop.Direction};{number(stop.BackwardTolerance)};'
                        f'{number(stop.ForwardTolerance)};{stop.Cars}')

    @staticmethod
    def _station_command(station) -> str:
        # 양쪽 문 값은 좌우를 맞바꾼다.
        doors = {(True, True): 'B', (True, False): 'R', (False, True): 'L', (False, False): 'N'}[
            (bool(station.OpenLeftDoors), bool(station.OpenRightDoors))]
        arrival = 'D' if station.Dummy else _STOP_MODES.get(station.StopMode, '')
        departure = {StationType.ChangeEnds: 'C'}.get(station.Type, '')
        name = plain_text(station.Name)
        return (f'.Sta {name};{arrival};{departure};;{doors};{int(bool(station.ForceStopSignal))};;;'
                f'{number(station.StopTime)};{number(station.PassengerRatio * 100.0)}')
