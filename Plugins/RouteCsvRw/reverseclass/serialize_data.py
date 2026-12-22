import math
import os

from Plugins.RouteCsvRw.reverseclass.context import ReverseContext, number, plain_text

_STRUCTURES = {
    'RailObjects': 'Rail', 'Ground': 'Ground',
    'WallL': 'WallL', 'WallR': 'WallR', 'DikeL': 'DikeL', 'DikeR': 'DikeR',
    'FormL': 'FormL', 'FormR': 'FormR', 'FormCL': 'FormCL', 'FormCR': 'FormCR',
    'RoofL': 'RoofL', 'RoofR': 'RoofR', 'RoofCL': 'RoofCL', 'RoofCR': 'RoofCR',
    'CrackL': 'CrackL', 'CrackR': 'CrackR', 'FreeObjects': 'FreeObj',
    'Beacon': 'Beacon', 'WeatherObjects': 'Weather',
}


class SerializeRouteData:
    """Options, Route, Structure, Texture 구역 (측점이 없는 명령)"""

    @staticmethod
    def header_lines(ctx: ReverseContext, object_path: str = '') -> list[str]:
        # 역방향의 오브젝트는 180도 돌아 측점 뒤쪽으로 뻗는다. 기본값(0)은 측점만 보고 지우므로
        # 아직 보이는 오브젝트가 사라질 수 있어, 실제 크기로 판단하는 1 을 쓴다.
        lines = ['With Options', f'.BlockLength {number(ctx.interval)}', '.ObjectVisibility 1']
        if ctx.data.SignedCant:
            lines.append('.CantBehavior 1')
        x, y, z, degrees = SerializeRouteData._start_point(ctx)
        lines += ['With Route', f'.Comment {plain_text(ctx.route.Comment)} - Reversed',
                  f'.Elevation {number(y)}', f'.PositionX {number(x)}',
                  f'.PositionY {number(z)}', f'.Direction {degrees:.10f}']
        lines.append('With Structure')
        structure = ctx.data.Structure
        for attribute, command in _STRUCTURES.items():
            for index, obj in (getattr(structure, attribute, None) or {}).items():
                SerializeRouteData._add_object(lines, f'.{command}({index})', obj, object_path)
        for mode, poles in (structure.Poles or {}).items():
            for index, obj in poles.items():
                SerializeRouteData._add_object(lines, f'.Pole({mode};{index})', obj, object_path)
        lines.append('With Texture')
        for index, obj in (ctx.data.Backgrounds or {}).items():
            SerializeRouteData._add_object(lines, f'.Background({index})', obj, object_path)
        return lines

    @staticmethod
    def _start_point(ctx: ReverseContext):
        """정방향 종점의 좌표와 반대 방위각"""
        elements = ctx.route.Tracks[0].Elements
        element = elements[min(ctx.last - ctx.first, len(elements) - 1)]
        position, direction = element.WorldPosition, element.WorldDirection
        degrees = (math.degrees(math.atan2(direction.z, direction.x)) + 180.0) % 360.0
        return position.x, position.y, position.z, degrees

    @staticmethod
    def _add_object(lines, command, obj, object_path):
        path = obj[0] if isinstance(obj, (list, tuple)) and obj else obj
        if not isinstance(path, str) or not path:
            return
        if object_path:
            try:
                path = os.path.relpath(path, object_path)
            except ValueError:
                pass  # 다른 드라이브: 절대 경로 유지
        lines.append(f'{command} ' + path.replace('/', '\\'))
