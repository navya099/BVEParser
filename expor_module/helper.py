import math

from OpenBveApi.Math.Vectors.Vector3 import Vector3
from OpenBveApi.World.Transformations import Transformation
from Plugins.RouteCsvRw.ObjectDictionary import ObjectDictionary


def to_export_xyz(vector: Vector3):
    """BVE X/Y(up)/Z(forward) -> export X/Y(forward)/Z(up)."""
    return vector.x, vector.z, vector.y


def track_transformation(element):
    """Preserve the parser's basis ordering without mutating the element."""
    transformation = Transformation()
    transformation.X = element.WorldSide
    transformation.Y = element.WorldUp
    transformation.Z = element.WorldDirection
    return transformation


def horizontal_direction(vector):
    """Return the normalized BVE horizontal direction (X, Z)."""
    x, z = vector.x, vector.z
    length = math.hypot(x, z)
    if length > 0:
        x /= length
        z /= length
    return x, z


def index_track_elements(elements):
    """Match the former next(...) lookup: keep the first element per station."""
    result = {}
    for element in elements:
        if element is not None:
            result.setdefault(element.StartingTrackPosition, element)
    return result


def calculate_world_position(origin_coord: Vector3, track_position: float,
                             starting_distance: float, world_side: Vector3,
                             world_up: Vector3, world_direction: Vector3,
                             *, lateral=0.0, vertical=0.0) -> Vector3:
    """Local offsets in the rail basis, with absolute target station.

    The origin is the rail position at track_position, not a local offset.
    Preserve the FreeObj arithmetic ordering and never mutate the origin.
    """
    dz = starting_distance - track_position
    return origin_coord + (lateral * world_side + vertical * world_up + dz * world_direction)


def get_object_name(index: int, obj_dict: ObjectDictionary):
    """Normalize the parser's string and [path] object representations."""
    obj = obj_dict.get(index) if obj_dict is not None else None
    if isinstance(obj, (list, tuple)):
        obj = obj[0] if obj else None
    if isinstance(obj, str):
        return obj
    return getattr(obj, 'path', None)


# 오브젝트 파일에 면(face)을 만드는 명령이 하나도 없으면 빈 오브젝트 (null.csv 등)
_GEOMETRY_COMMANDS = {
    '.csv': ('addface', 'addface2', 'cube', 'cylinder'),
    '.b3d': ('face', 'face2', 'cube', 'cylinder'),
}


def is_empty_object(path, *, cache=None):
    """레일 오브젝트가 아무것도 그리지 않는지 (파일 이름이 null 이거나 csv/b3d 에 면 명령이 없음).
    읽지 못하거나 그 밖의 형식(.x, .obj ...)은 그린다고 본다."""
    if cache is not None and path in cache:
        return cache[path]
    import os
    import re
    stem, ext = os.path.splitext(os.path.basename(path.replace('\\', '/')))
    empty = stem.lower() == 'null'
    commands = _GEOMETRY_COMMANDS.get(ext.lower())
    if not empty and commands is not None:
        try:
            from OpenBveApi.System.TextEncoding import TextEncoding
            lines, _ = TextEncoding.read_lines(path)
            empty = not any(re.match(r'\s*(' + '|'.join(commands) + r')\b', line.lower()) for line in lines)
        except (OSError, UnicodeError, LookupError):
            empty = False
    if cache is not None:
        cache[path] = empty
    return empty


def rail_drawn(data, block, rail_key, *, cache=None):
    """이 블록에서 레일 오브젝트가 무언가를 그리는지 (RailType 이 빈 오브젝트면 0). 모르면 1"""
    types = block.RailType
    if rail_key >= len(types):
        return 1
    objs = data.Structure.RailObjects.get(types[rail_key]) if data.Structure.RailObjects else None
    if not objs:
        return 1
    path = objs[0] if isinstance(objs, (list, tuple)) else getattr(objs, 'path', None)
    if not isinstance(path, str):
        return 1
    return 0 if is_empty_object(path, cache=cache) else 1