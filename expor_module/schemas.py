from dataclasses import dataclass, field

@dataclass
class AlignmentRecord:
    """BVE 선로 데이터를 추출하기 위한 데이터셋
    Attributes:
        starting_distance: 측점(m)
        x: 절대좌표 x
        y: 절대좌표 y
        z: 절대좌표 y
        direction_x: 방향벡터 (WorldDirection) x
        direction_y: 방향벡터 (WorldDirection) y
        direction_z: 방향벡터 (WorldDirection) z
        side_x: 좌우 방향 벡터 (WorldSide) x
        side_y: 좌우 방향 벡터 (WorldSide) y
        side_z: 좌우 방향 벡터 (WorldSide) z
        up_x: 상하 방향 벡터 (WorldUp) x
        up_y: 상하 방향 벡터 (WorldUp) y
        up_z: 상하 방향 벡터 (WorldUp) z
        curve_cant: 캔트(m)
        pitch: 구배(0.001)
        radius: 곡선 반경(m). 음수이면 좌측 양수면 우측
    """
    starting_distance: float  # 측점 (m)
    x: float
    y: float
    z: float                  # 선로 중심 월드 좌표
    direction_x: float
    direction_y: float
    direction_z: float

    side_x: float
    side_y: float
    side_z: float             # 좌우 방향 벡터 (WorldSide)
    up_x: float
    up_y: float
    up_z: float               # 상하 방향 벡터 (WorldUp)
    curve_cant: float         # 캔트
    pitch: float              # 구배
    radius: float             # 곡선반경

@dataclass
class StructureRecord:
    """BVE구조물 정보 추출을 위한 데이터클래스
    Attributes:
        starting_distance: 측점(m)
        category: 분류( wall, dike, freeobj , form, 등)
        rail_key: 배치 기준 레일 인덱스
        object_name: 오브젝트 명칭
        x: 오브젝트 삽입 기준점 x좌표
        y: 오브젝트 삽입 기준점 y좌표
        z: 오브젝트 삽입 기준점 z좌표
    """
    starting_distance: float
    category: str             # 구분 ("wall" 등)
    rail_key: int
    object_name: str          # 오브젝트 명칭/인덱스
    x: float
    y: float
    z: float                  # 오브젝트 삽입 기준점 좌표


@dataclass(frozen=True)
class BlockRecord:
    """Legacy TXT block view; station and pitch come from RouteData."""
    starting_distance: float
    x: float
    y: float
    z: float
    bearing: float
    radius: float
    cant: float
    pitch: float
    height: float


@dataclass(frozen=True)
class RailRecord:
    starting_distance: float
    rail_key: int
    x: float
    y: float
    z: float
    visible: int
    drawn: int


@dataclass(frozen=True)
class StationRecord:
    starting_distance: float
    x: float
    y: float
    name: str


@dataclass(frozen=True)
class FormRecord:
    starting_distance: float
    primary_rail: int
    secondary_rail: int
    roof_type: int
    form_type: int


@dataclass(frozen=True)
class FreeObjectRecord:
    track_position: float
    rail_key: int
    object_type: int
    name: str
    x: float
    y: float
    z: float


@dataclass
class RouteExportData:
    """One in-memory snapshot for all writers; no parser or file handles.

    alignments: track-element view (CSV/DXF/LandXML).
    blocks: historical block view (TXT), deliberately not derived from
    alignments because FirstUsedBlock, padding and pitch semantics differ.
    """
    alignments: list[AlignmentRecord] = field(default_factory=list)
    structures: list[StructureRecord] = field(default_factory=list)
    blocks: list[BlockRecord] = field(default_factory=list)
    rails: list[RailRecord] = field(default_factory=list)
    stations: list[StationRecord] = field(default_factory=list)
    forms: list[FormRecord] = field(default_factory=list)
    free_objects: list[FreeObjectRecord] = field(default_factory=list)
