"""지정한 선로가 0번 레일이 되는 정방향 루트를 적는다. `.Switch` 는 쓰지 않는다.

레일과 구조물은 Rerouter 의 결과로 다시 적고, 나머지(옵션, 열차, 오브젝트 정의, 역 시각표,
안내방송, 신호 등)는 원본 명령을 글자 그대로 두고 측점만 새 0번 레일에 맞춘다.
"""
import math
import os
import re
from collections import Counter

from Plugins.RouteCsvRw.network.path_input import resolve_path
from Plugins.RouteCsvRw.network.rail_network import PathSegment, RailNetwork
from Plugins.RouteCsvRw.network.reroute import Rerouter
from Plugins.RouteCsvRw.reverseclass.alignment_reverse import AlignmentReverse
from Plugins.RouteCsvRw.reverseclass.context import ForwardContext, number
from Plugins.RouteCsvRw.reverseclass.create_route import CreateRouteFILE
from Plugins.RouteCsvRw.reverseclass.object_reverse import ObjectReverse
from Plugins.RouteCsvRw.reverseclass.rail_reverse import RailReverse
from loggermodule import logger

# Rerouter 의 결과로 다시 적는 명령
_REWRITTEN = {'rail', 'railstart', 'railend', 'railtype', 'curve', 'pitch', 'turn', 'height', 'freeobj',
              'wall', 'wallend', 'dike', 'dikeend', 'pole', 'poleend', 'form', 'crack',
              'limit', 'raillimit', 'switch', 'switcht', 'playerpath'}
# 레일 번호에 딸려 있어 그대로 옮길 수 없는 명령
_NOT_MOVED = {'railbuffer', 'railaccuracy', 'railadhesion', 'patternobj', 'patternend', 'pointofinterest', 'poi'}
# 구간 중간에서 시작할 때 앞에서 마지막으로 적힌 값을 이어받아야 하는 명령
_STATES = {'back': 'back', 'background': 'back', 'ground': 'ground', 'fog': 'fog', 'brightness': 'brightness',
           'adhesion': 'adhesion', 'accuracy': 'accuracy', 'rain': 'rain', 'snow': 'snow',
           'dynamiclight': 'dynamiclight', 'ambientlight': 'ambientlight',
           'directionallight': 'directionallight', 'lightdirection': 'lightdirection'}
_START_POINT = {'elevation', 'positionx', 'positiony', 'direction'}
_COMMAND = re.compile(r'\s*([a-z]*)\s*\.\s*([a-z]+)\s*(.*)', re.IGNORECASE | re.DOTALL)


class ForwardRouteWriter:
    """적용이 끝난 루트를 다른 선로로 달리는 정방향 CSV 로 변환. 입력 데이터는 변경하지 않는다."""
    _DIRECTION = '정방향'

    def __init__(self, data, current_route, object_path: str = '', path: str = 'route'):
        """path: 달릴 선로 (path_input 참고)"""
        self.data, self.route = data, current_route
        self.object_path, self.path = object_path, path
        self.warnings: list[str] = []

    def save(self, file_path: str):
        header, commands = self.render()
        CreateRouteFILE.save_csv(header, commands, file_path)
        logger.info(f'선로를 바꾼 정방향 루트 저장: {file_path}')

    def render(self, offset: float = None, joint: bool = False):
        """(머리말, {측점: [명령]}). offset: 첫 블록에 줄 새 측점. 없으면 원래 측점. joint: 끝에 다른 루트를 잇는다"""
        self._plan()
        self.rerouter = Rerouter(self.data, self.route, self.network, self.segments, forward=True, joint=joint)
        data, route = self.rerouter.build()
        self.warnings = self.rerouter.warnings
        self.stations = route.Stations
        self.ctx = ctx = ForwardContext(data, route, self.network.first * self.network.interval
                                        if offset is None else offset)
        AlignmentReverse.reverse(ctx)
        RailReverse.reverse(ctx)
        ObjectReverse.reverse_track_objects(ctx)
        header, track = self._split_source()
        self._limits(track)
        self._copy_commands(track)
        start = self.rerouter.track
        return self._header(header, start.position[0], float(start.heading[0])), ctx.commands

    def _plan(self):
        """달릴 선로를 정한다."""
        if self.data.SourceIsRW:
            raise ValueError(f'{self._DIRECTION} 선로 변경은 CSV 루트만 지원합니다. (RW 루트)')
        if any(abs(unit - 1.0) > 1e-9 for unit in self.data.SourceUnits):
            raise ValueError(f'{self._DIRECTION} 선로 변경은 Options.UnitOfLength 를 쓰는 루트를 지원하지 않습니다.')
        self.network = network = RailNetwork(self.data)
        self.segments = (resolve_path(self.path, self.data, network) if self.path
                         else [PathSegment(0, len(network.active) - 1, 0)])
        for s in self.segments:
            logger.info(f'{self._DIRECTION} 운행 경로: 측점 {network.position(s.start):g}~{network.position(s.end):g} {s.rail}번 레일')

    # ---- 원본 명령 ----
    def _split_source(self):
        """(측점 없는 구역의 명령, [(측점, 이름, 인자, 원문)])"""
        header, track, states = [], [], {}
        self.skipped_stations, self.skipped_name = 0, None  # 구간 앞에서 잘린 역의 수와 마지막 이름
        start = self.network.position(0)
        end = self.network.position(len(self.network.active) - 1)
        section, position = '', start
        for text in self.data.SourceCommands:
            try:
                position = float(text)
                continue
            except ValueError:
                pass
            words = text.split(None, 1)
            if words[0].lower() == 'with':
                section = words[1].strip().strip(',').lower() if len(words) > 1 else ''
                if section != 'track':
                    header.append(text)
                continue
            match = _COMMAND.fullmatch(text)
            space = (match[1] or section).lower() if match else section
            if space != 'track':
                header.append(text)
            elif match:
                arguments = match[3].strip()
                if arguments.startswith('(') and arguments.endswith(')'):
                    arguments = arguments[1:-1]
                name = match[2].lower()
                command = (max(position, start), name, arguments, f'.{match[2]} {match[3]}'.strip())
                if start <= position <= end or name in ('limit', 'raillimit') and position < start:
                    track.append(command)
                elif position < start and name in _STATES:
                    states[_STATES[name]] = command
                elif position < start and name in ('sta', 'station'):
                    self.skipped_stations += 1
                    self.skipped_name = arguments.split(';')[0].strip()
        return header, [*states.values(), *track]

    def _header(self, source, position, heading: float) -> list[str]:
        """원본 머리말에서 시점 좌표와, 자유 오브젝트로 옮긴 레일 정의만 바꾼다."""
        x, y, z = map(float, position)
        degrees = math.degrees(heading) % 360.0
        lines, section = [], ''
        structure = self.rerouter.structure
        for text in source:
            words = text.split(None, 1)
            if words[0].lower() == 'with':
                section = words[1].strip().strip(',').lower() if len(words) > 1 else ''
                lines.append(text)
                continue
            match = _COMMAND.fullmatch(text)
            space, name = ((match[1] or section).lower(), match[2].lower()) if match else ('', '')
            if space == 'route' and name in _START_POINT:
                continue
            if space == 'structure' and name == 'rail':
                index = re.match(r'\(\s*(\d+)\s*\)', match[3])
                if index and int(index[1]) in self.rerouter.rail_sections:
                    path = structure.RailObjects[int(index[1])]
                    lines.append(f'Structure.Rail({index[1]}) {self._relative(path)}')
                    continue
            lines.append(text)
        lines += ['With Route', f'.Elevation {number(y)}', f'.PositionX {number(x)}', f'.PositionY {number(z)}',
                  f'.Direction {degrees:.10f}']
        added = [index for index in structure.FreeObjects if index not in self.data.Structure.FreeObjects]
        if added:
            lines.append('With Structure')
            lines += [f'.FreeObj({index}) {self._relative(structure.FreeObjects[index])}' for index in added]
        return lines

    def _relative(self, path: str) -> str:
        if self.object_path:
            try:
                path = os.path.relpath(path, self.object_path)
            except ValueError:
                pass  # 다른 드라이브: 절대 경로 유지
        return path.replace('/', '\\')

    def moved(self, position: float) -> float:
        """원본 측점이 놓인 새 측점"""
        return self.ctx.mirror(self.rerouter._moved(position))

    def _copy_commands(self, track):
        dropped, station = Counter(), self.skipped_stations - 1
        for position, name, arguments, text in track:
            if name in ('sta', 'station'):
                station += 1
                text = self._station(station, name, arguments, text)
            if name in _NOT_MOVED:
                dropped[name] += 1
            elif name not in _REWRITTEN:
                self.ctx.add(self.moved(position), text)
        if dropped:
            self.warnings.append('레일 번호에 딸린 명령을 옮기지 않았습니다: ' +
                                 ', '.join(f'.{name} {count}개' for name, count in dropped.items()))

    def _station(self, index, name, arguments, text):
        """다른 선로로 지나는 역은 문이 열리는 쪽만 승강장에 맞춘다."""
        if index >= len(self.stations):
            return text
        old, new = self.route.Stations[index], self.stations[index]
        doors = bool(new.OpenLeftDoors), bool(new.OpenRightDoors)
        if name != 'sta' or doors == (bool(old.OpenLeftDoors), bool(old.OpenRightDoors)):
            return text
        values = arguments.split(';')
        values += [''] * (5 - len(values))
        values[4] = {(True, True): 'B', (True, False): 'L', (False, True): 'R', (False, False): 'N'}[doors]
        return '.Sta ' + ';'.join(values)

    # ---- 속도 제한 ----
    def _limits(self, track):
        """달리는 레일의 .RailLimit 을 .Limit 으로 바꾼다. 없으면 0번 레일의 .Limit 을 쓴다."""
        events = [(position, order, name, arguments)
                  for order, (position, name, arguments, _) in enumerate(track) if name in ('limit', 'raillimit')]
        # 같은 측점의 제한을 모두 읽은 뒤에 선로가 바뀐 것으로 본다
        events += [(self.network.position(s.start), len(track), 'path', s.rail) for s in self.segments]
        events.sort(key=lambda e: e[:2])
        main, own, rail, written = None, {}, self.segments[0].rail, None
        for i, (position, _, name, arguments) in enumerate(events):
            if name == 'limit':
                main = arguments.strip()
            elif name == 'raillimit':
                key, _, value = arguments.partition(';')
                if key.strip().isdigit():
                    own[int(key)] = (position, value.strip())
            else:
                rail = arguments
            if i + 1 < len(events) and events[i + 1][0] == position:
                continue
            wanted = main
            if rail in own and rail != 0 and self._unbroken(rail, own[rail][0], position):
                wanted = own[rail][1]
            wanted = '0' if wanted is None else wanted
            if wanted != (written if written is not None else '0'):
                self.ctx.add(self.moved(position), f'.Limit {wanted}')
            written = wanted

    def _unbroken(self, rail, start, end) -> bool:
        """같은 번호를 다른 선로에 다시 쓴 경우 앞 선로의 제한을 이어받지 않는다."""
        a, b = self.network.node(start), self.network.node(end)
        return bool(self.network.active[a:b + 1, self.network.index[rail]].all())
