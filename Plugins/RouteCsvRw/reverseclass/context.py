"""역방향 변환이 공유하는 좌표 규칙.

정방향 노드 i(측점 i*L)는 역방향 노드 k = last - i 에 대응한다.
구간 데이터(곡선, 구배, 레일 종류, 벽 등)는 노드 사이에 걸리므로
역방향 구간 k 는 정방향 블록 last - 1 - k 의 값을 쓴다.
정방향 데이터는 읽기만 하고 고치지 않는다.
"""
import math

from Plugins.RouteCsvRw.RouteData import RouteData
from RouteManager2.CurrentRoute import CurrentRoute


def number(value: float) -> str:
    """CSV 용 숫자. 부동소수 찌꺼기와 -0 을 없앤다."""
    return f'{round(value, 6) + 0.0:.6f}'.rstrip('0').rstrip('.')


def plain_text(value) -> str:
    """명령 구분자(쉼표, 세미콜론, 줄바꿈)를 공백으로 바꿔 인자 하나로 쓸 수 있게 한다."""
    return ' '.join(str(value or '').replace(',', ' ').replace(';', ' ').split())


class ReverseContext:
    sign = -1  # 좌우와 회전 방향의 부호

    def __init__(self, data: RouteData, current_route: CurrentRoute):
        self.data = data
        self.route = current_route
        self.interval = data.BlockInterval
        self.first = max(0, data.FirstUsedBlock)
        # 마지막 측점이 블록 중간이면 그 블록 끝까지 포함해야 블록 경계가 어긋나지 않는다.
        last = math.ceil(data.TrackPosition / self.interval - 0.001)
        self.last = max(self.first, min(last, len(data.Blocks) - 1))
        self.length = self.last * self.interval
        self.node_count = self.last - self.first + 1
        self.commands: dict[float, list[str]] = {}

    def mirror(self, track_position: float) -> float:
        return self.length - track_position

    def position(self, k: int) -> float:
        return k * self.interval

    def node_block(self, k: int):
        """역방향 노드 k 와 같은 지점의 정방향 블록"""
        return self.data.Blocks[self.last - k]

    def segment_block(self, k: int):
        """역방향 구간 k 가 지나는 정방향 블록. 종점 이후는 None"""
        return self.data.Blocks[self.last - 1 - k] if 0 <= k < self.node_count - 1 else None

    def arriving(self, rail):
        """이 노드에 도착하는 레일의 위치. 정방향에서 노드를 떠나는 위치(RailStart)다"""
        return rail.RailStart

    def leaving(self, rail):
        return rail.RailEnd

    def add(self, track_position: float, command: str, first: bool = False):
        """first: 같은 측점의 다른 명령보다 먼저 적는다. 레일이 끝나기 전에 부속물부터 끝낼 때 쓴다."""
        commands = self.commands.setdefault(round(track_position, 6) + 0.0, [])
        commands.insert(0 if first else len(commands), command)


class ForwardContext(ReverseContext):
    """같은 기록기로 정방향 루트를 적는다. 블록과 측점의 순서가 그대로다."""
    sign = 1

    def __init__(self, data: RouteData, current_route: CurrentRoute, offset: float = 0.0):
        """offset: 첫 블록의 측점"""
        super().__init__(data, current_route)
        self.offset = offset

    def mirror(self, track_position: float) -> float:
        return track_position + self.offset

    def position(self, k: int) -> float:
        return k * self.interval + self.offset

    def node_block(self, k: int):
        return self.data.Blocks[self.first + k]

    def segment_block(self, k: int):
        return self.data.Blocks[self.first + k] if 0 <= k < self.node_count - 1 else None

    def arriving(self, rail):
        return rail.RailEnd

    def leaving(self, rail):
        return rail.RailStart
