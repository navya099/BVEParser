"""여러 루트를 접속점에서 이어 하나의 루트로 만든다.

결합 파일은 한 줄에 `루트 파일;시작 측점;끝 측점;주행 선로` 를 적는다. 측점과 레일 번호는 그 루트 기준이고,
비워 두면 시작은 처음, 끝은 마지막, 선로는 0번이다. `;` 나 `#` 로 시작하는 줄은 주석이다.

각 루트를 접속하는 선로가 0번 레일이 되도록 다시 적은 뒤 차례로 잇는다. BVE 의 레일과 구조물은 0번 레일에
대한 간격으로 적히므로, 뒤 루트는 앞 루트가 끝나는 자리와 방향에 저절로 맞춰진다.
"""
import copy
import math
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from types import SimpleNamespace

from OpenBveApi.System.TextEncoding import TextEncoding
from Plugins.RouteCsvRw.network.forward_route import ForwardRouteWriter
from Plugins.RouteCsvRw.reverseclass.create_route import CreateRouteFILE
from loggermodule import logger

# 번호를 함께 쓰는 정의. 좌우 한 쌍은 같은 번호로 불린다
_FAMILIES = {'rail': 'rail', 'freeobj': 'freeobj', 'ground': 'ground', 'beacon': 'beacon',
             'background': 'background', 'back': 'background', 'weather': 'weather',
             'walll': 'wall', 'wallr': 'wall', 'dikel': 'dike', 'diker': 'dike', 'crackl': 'crack', 'crackr': 'crack',
             **{f'form{side}': 'form' for side in ('l', 'r', 'cl', 'cr')},
             **{f'roof{side}': 'roof' for side in ('l', 'r', 'cl', 'cr')}}
# 측점 명령에서 그 번호가 적히는 자리
_USES = {'rail': [(3, 'rail')], 'railtype': [(1, 'rail')], 'freeobj': [(1, 'freeobj')],
         'wall': [(2, 'wall')], 'dike': [(2, 'dike')], 'crack': [(2, 'crack')],
         'form': [(2, 'roof'), (3, 'form')], 'ground': [(0, 'ground')], 'beacon': [(1, 'beacon')],
         'back': [(0, 'background')], 'background': [(0, 'background')]}
_DEFINITION = re.compile(r'\s*(?:(\w+)\s*)?\.\s*(\w+)\s*\(\s*(\d+)\s*\)\s*(\.\s*\w+)?\s*(.*)', re.DOTALL)
_COMMAND = re.compile(r'\.(\w+)\s*(.*)', re.DOTALL)
# 앞 루트에서 켠 채로 끝났을 때 뒤 루트가 정하지 않으면 되돌릴 기본값
_RESETS = {'limit': '0', 'fog': '0;0', 'brightness': '255', 'adhesion': '100', 'accuracy': '2'}
_MATCH = 0.5  # m. 접속점에서 양쪽 루트의 선로가 같은 자리에 있다고 보는 거리


class JoinError(ValueError):
    """결합 파일의 문제. 메시지는 사용자에게 그대로 보여 준다."""


@dataclass
class Piece:
    file: str
    start: float = None
    end: float = None
    path: str = None


@dataclass
class _Rendered:
    header: list
    commands: dict
    length: float
    first: dict  # 시작 노드의 {레일: (x, y)}
    last: dict
    excess: float  # 끝 노드가 접속점보다 더 간 거리(m)
    cut_station: str  # 시작점 앞에서 잘린 마지막 역
    warnings: list = field(default_factory=list)


def read_join_file(path: str) -> list[Piece]:
    folder = os.path.dirname(os.path.abspath(path))
    pieces = []
    with open(path, encoding=TextEncoding.get_system_encoding_from_file(path), errors='replace') as file:
        for number, line in enumerate(file, 1):
            line = line.strip().lstrip('\ufeff')
            if not line or line[0] in ';#':
                continue
            name, *values = [value.strip() for value in line.split(';')]
            values = (values + [''] * 3)[:3]
            try:
                start, end = (float(value) if value else None for value in values[:2])
            except ValueError:
                raise JoinError(f'{number}행: 측점을 읽을 수 없습니다. "루트 파일;시작;끝;주행 선로" 로 적으세요.') from None
            pieces.append(Piece(_find(name, folder, number), start, end, _local(values[2], folder) or None))
    if len(pieces) < 2:
        raise JoinError('결합할 루트를 두 줄 이상 적어야 합니다.')
    return pieces


def _local(path: str, folder: str) -> str:
    """주행 선로 파일은 결합 파일이 있는 폴더에서도 찾는다."""
    near = os.path.join(folder, path.replace('\\', os.sep))
    return near if path and os.path.isfile(near) else path


def _find(name: str, folder: str, number: int) -> str:
    """결합 파일의 폴더부터 위로 올라가며 루트 파일을 찾는다."""
    name = name.strip('"').replace('\\', os.sep)
    while True:
        path = os.path.join(folder, name)
        if os.path.isfile(path):
            return os.path.normpath(path)
        parent = os.path.dirname(folder)
        if parent == folder:
            raise JoinError(f'{number}행: 루트 파일이 없습니다: {name}')
        folder = parent


def _title(path: str) -> str:
    return os.path.basename(os.path.dirname(path)) + '/' + os.path.basename(path)


def _crop(data, route, piece: Piece, last: bool):
    """[start, end) 구간만 남긴 데이터. 원본은 바꾸지 않는다."""
    L = data.BlockInterval
    first = max(0, data.FirstUsedBlock)
    low, high = first * L, data.TrackPosition
    start = low if piece.start is None else piece.start
    end = high if piece.end is None else piece.end
    name = _title(piece.file)
    if not low <= start < end <= math.ceil(high / L - 0.001) * L:
        raise JoinError(f'{name}: 구간 {start:g}~{end:g} 이 노선 범위 {low:g}~{high:g} 를 벗어나거나 순서가 바뀌었습니다.')
    a, b = int(start / L + 0.5), int(end / L + 0.5)
    if a >= b:
        raise JoinError(f'{name}: 구간이 너무 짧습니다.')
    cropped = copy.copy(data)
    cropped.FirstUsedBlock, cropped.TrackPosition = a, b * L
    if not last:
        # 접속점 너머는 다음 루트가 그린다
        cropped.Blocks = data.Blocks[:b + 1]
        end_block = cropped.Blocks[b] = copy.copy(data.Blocks[b])
        end_block.RailFreeObj, end_block.GroundFreeObj, end_block.RailPole = {}, [], {}
    tracks = {key: SimpleNamespace(Elements=track.Elements[a - first:]) for key, track in route.Tracks.items()}
    return cropped, SimpleNamespace(Comment=route.Comment, Stations=route.Stations, Tracks=tracks), name


def _render(loader, piece: Piece, last: bool, offset: float) -> _Rendered:
    data, route, name = _crop(loader.current_route.route_data, loader.current_route, piece, last)
    try:
        writer = ForwardRouteWriter(data, route, loader.object_path, piece.path)
        header, commands = writer.render(offset, joint=not last)
    except ValueError as error:
        raise JoinError(f'{name}: {error}') from error
    blocks = writer.ctx.data.Blocks
    n = writer.ctx.node_count - 1
    first = {k: (r.RailStart.x, r.RailStart.y) for k, r in blocks[0].Rails.items() if k == 0 or r.RailStarted}
    ending = {k: (r.RailEnd.x, r.RailEnd.y) for k, r in blocks[n].Rails.items()
              if k == 0 or (k in blocks[n - 1].Rails and blocks[n - 1].Rails[k].RailStarted)}
    return _Rendered(header, commands, n * writer.ctx.interval, first, ending, writer.rerouter.excess, writer.skipped_name,
                     [f'{name}: {warning}' for warning in writer.warnings])


class RouteJoiner:
    def __init__(self, pieces: list[Piece], encoding=None):
        self.pieces, self.encoding = pieces, encoding
        self.warnings: list[str] = []

    def save(self, file_path: str, progress=None):
        """progress: 0~100 을 받는 함수"""
        from RouteLoader import RouteLoader
        self.header, self.commands, self.numbers = [], {}, {}
        offset, previous, object_path, interval = 0.0, None, None, None
        for index, piece in enumerate(self.pieces):
            loader = RouteLoader(piece.file, encoding=self.encoding)
            try:
                success, error = loader.load(
                    None if progress is None else
                    lambda p, i=index: progress(int((i + p / 100.0 * 0.8) / len(self.pieces) * 100)))
                if not success:
                    raise JoinError(f'{_title(piece.file)}: {error}')
                for name in loader.warnings:
                    self.warnings.append(f'{_title(piece.file)}: $Include 파일이 없습니다: {name}')
                L = loader.current_route.route_data.BlockInterval
                if interval not in (None, L):
                    raise JoinError(f'블록 길이가 다른 루트는 결합할 수 없습니다. ({interval:g}m, {L:g}m)')
                folder = os.path.normcase(os.path.abspath(loader.object_path))
                if object_path not in (None, folder):
                    raise JoinError('같은 Railway 폴더에 있는 루트끼리만 결합할 수 있습니다.')
                interval, object_path = L, folder
                part = _render(loader, piece, index == len(self.pieces) - 1, offset)
            finally:
                loader.close()
            self.warnings += part.warnings
            if previous is not None:
                self._report_joint(previous, part, offset)
            self._append(part, offset, index == 0)
            previous, offset = part, offset + part.length
        self._check_stations()
        for message in self.warnings:
            logger.warning(message)
        CreateRouteFILE.save_csv(self.header, self.commands, file_path)
        if progress is not None:
            progress(100)
        logger.info(f'결합한 루트 저장: {file_path}')

    def _report_joint(self, before: _Rendered, after: _Rendered, offset: float):
        """접속점에서 양쪽 선로가 얼마나 겹치는지 알린다. 접속 레일을 잘못 고르면 0번만 맞는다."""
        others = [k for k in after.first if k != 0 and k < 200 and math.hypot(*after.first[k]) > _MATCH]
        met = [k for k in others if any(math.dist(after.first[k], point) <= _MATCH for point in before.last.values())]
        near = [k for k in before.last if k != 0 and k < 200 and math.hypot(*before.last[k]) > _MATCH]
        logger.info(f'접속점 {offset:g}: 뒤 루트의 옆 선로 {len(others)}개 중 {len(met)}개가 앞 루트와 이어집니다.')
        if abs(before.excess) > 0.01:
            logger.info(f'접속점 {offset:g}: 블록 길이에 맞추느라 앞뒤로 {abs(before.excess):.1f}m '
                        f'{"벌어집니다" if before.excess > 0 else "겹칩니다"}.')
        if others and near and not met:
            self.warnings.append(f'측점 {offset:g} 의 접속점에서 옆 선로가 하나도 이어지지 않습니다. '
                                 '접속 측점과 레일 번호를 확인하세요.')

    # ---- 번호 정리 ----
    @staticmethod
    def _definitions(header):
        """({분류: {번호: {이름: 값}}}, [그 밖의 명령], {레일 종류: 주행음})"""
        found, others, runs, section = {}, [], {}, ''
        for text in header:
            words = text.split(None, 1)
            if words[0].lower() == 'with':
                section = words[1].strip().strip(',').lower() if len(words) > 1 else ''
                others.append(text)
                continue
            match = _DEFINITION.fullmatch(text)
            space = (match[1] or section).lower() if match else ''
            name = match[2].lower() if match else ''
            if space in ('structure', 'texture') and name in _FAMILIES:
                suffix = (match[4] or '').replace(' ', '').lower()
                value = match[5].strip()
                if value.startswith('(') and value.endswith(')'):
                    value = value[1:-1].strip()
                key = 'background' if name == 'back' else name
                entry = found.setdefault(_FAMILIES[name], {}).setdefault(int(match[3]), {})
                entry[key + ('' if suffix == '.load' else suffix)] = value
            elif space == 'train' and name in ('run', 'flange'):
                runs[name, int(match[3])] = match[5].strip()
            else:
                others.append(text)
        return found, others, runs

    @staticmethod
    def _same(entry):
        return tuple(sorted((k, v.replace('\\', '/').lower()) for k, v in entry.items()))

    def _merge_definitions(self, header, first: bool) -> dict:
        """이 루트의 {(분류, 번호): 새 번호}. 같은 파일이면 앞 루트의 번호를 함께 쓴다."""
        found, others, runs = self._definitions(header)
        if first:
            self.header = list(header)
            self.runs = dict(runs)
            for family, entries in found.items():
                self.numbers[family] = {index: self._same(entry) for index, entry in entries.items()}
            return {}
        unsupported = Counter(m[1].lower() for m in (re.match(r'\s*(signal|cycle)\b', t, re.I) for t in others) if m)
        for text in others:
            words = text.lower().split()
            if words[0] == 'with' and len(words) > 1 and words[1].strip(',') in ('signal', 'cycle'):
                unsupported[words[1].strip(',')] += 1
        if unsupported:
            self.warnings.append('뒤에 잇는 루트의 Signal, Cycle 정의는 옮기지 않았습니다.')
        changed, lines = {}, []
        for family, entries in found.items():
            known = self.numbers.setdefault(family, {})
            by_content = {}
            for index, content in known.items():
                by_content.setdefault(content, index)
            free = max([*known, *entries], default=-1) + 1
            for index, entry in entries.items():
                content = self._same(entry)
                # 레일은 종류마다 주행음이 달라 번호까지 같아야 함께 쓴다
                if known.get(index) == content and (family != 'rail' or self._run(runs, index) == self._run(self.runs, index)):
                    continue
                target = by_content.get(content) if family != 'rail' else None
                if target is None:
                    if index not in known:
                        target = index
                    else:
                        target, free = free, free + 1
                    known[target] = content
                    by_content.setdefault(content, target)
                    space = 'Texture' if family == 'background' else 'Structure'
                    for name, value in entry.items():
                        base, dot, suffix = name.partition('.')
                        lines.append(f'{space}.{base}({target}){dot}{suffix} {value}')
                    if family == 'rail':
                        for kind in ('run', 'flange'):
                            if (kind, index) in runs:
                                self.runs[kind, target] = runs[kind, index]
                                lines.append(f'Train.{kind.capitalize()}({target}) {runs[kind, index]}')
                if target != index:
                    changed[family, index] = target
        self.header += lines
        if changed:
            counts = Counter(family for family, _ in changed)
            logger.info('번호를 바꾼 정의: ' + ', '.join(f'{family} {count}개' for family, count in counts.items()))
        return changed

    @staticmethod
    def _run(runs, index):
        return runs.get(('run', index), '0').strip(' ;'), runs.get(('flange', index), '0').strip(' ;')

    @staticmethod
    def _renumber(text: str, changed: dict) -> str:
        match = _COMMAND.fullmatch(text)
        uses = _USES.get(match[1].lower()) if match else None
        if not uses:
            return text
        arguments = match[2].strip()
        if arguments.startswith('(') and arguments.endswith(')'):
            arguments = arguments[1:-1]
        values, touched = arguments.split(';'), False
        for position, family in uses:
            if position < len(values) and values[position].strip().isdigit():
                index = int(values[position])
                if family == 'roof' and index == 0:
                    continue  # 0 은 지붕 없음
                if (family, index) in changed:
                    values[position], touched = str(changed[family, index]), True
        return f'.{match[1]} ' + ';'.join(values) if touched else text

    # ---- 명령 ----
    def _append(self, part: _Rendered, offset: float, first: bool):
        changed = self._merge_definitions(part.header, first)
        commands = {p: [self._renumber(t, changed) for t in texts] for p, texts in part.commands.items()}
        self._drop_cut_stops(commands, part.cut_station)
        if not first:
            start = round(offset, 6) + 0.0
            opening = commands.setdefault(start, [])
            # 앞 루트의 상태가 이어지지 않도록 기본값을 먼저 적는다
            defaults = [self._renumber(t, changed) for t in ('.RailType 0;0', '.Ground 0', '.Back 0')]
            written = {name for name in map(self._name, opening)}
            before = {self._name(t) for texts in self.commands.values() for t in texts}
            defaults += [f'.{name.capitalize()} {value}' for name, value in _RESETS.items()
                         if name in before and name not in written]
            opening[:0] = defaults
            self._merge_station(commands)
        for position, texts in commands.items():
            self.commands.setdefault(position, []).extend(texts)

    @staticmethod
    def _name(text):
        match = _COMMAND.fullmatch(text)
        return match[1].lower() if match else ''

    @staticmethod
    def _stations(commands):
        """[(측점, 자리, 역 이름 또는 None(정차 위치))] 를 순서대로"""
        result = []
        for position in sorted(commands):
            for i, text in enumerate(commands[position]):
                match = _COMMAND.fullmatch(text)
                name = match[1].lower() if match else ''
                if name in ('sta', 'station'):
                    result.append((position, i, match[2].strip().lstrip('(').split(';')[0].strip()))
                elif name in ('stop', 'stoppos'):
                    result.append((position, i, None))
        return result

    def _drop_cut_stops(self, commands, cut_station):
        """역은 시작점 앞에서 잘리고 정차 위치만 남으면 뺀다. 두면 앞 루트의 마지막 역에 붙는다."""
        orphans = []
        for item in self._stations(commands):
            if item[2] is not None:
                break
            orphans.append(item)
        before = self._stations(self.commands)
        # 앞 루트의 마지막 역이 같은 역이고 정차 위치가 잘려 나갔으면 이어서 쓴다
        if not orphans or before and before[-1][2] is not None and before[-1][2] == cut_station:
            return
        for position, i, _ in sorted(orphans, reverse=True):
            del commands[position][i]
        logger.info(f'시작점에서 잘린 {cut_station}역의 정차 위치를 뺐습니다.')

    def _merge_station(self, commands):
        """접속점에 걸친 역이 양쪽 루트에 다 있으면 하나로 만든다."""
        before, after = self._stations(self.commands), self._stations(commands)
        last = max((i for i, s in enumerate(before) if s[2] is not None), default=None)
        if last is None or not after or after[0][2] is None or after[0][2] != before[last][2]:
            return
        remove = [after[0]]
        if last < len(before) - 1:  # 앞 루트에 정차 위치가 있으면 뒤 루트의 것은 뺀다
            for item in after[1:]:
                if item[2] is not None:
                    break
                remove.append(item)
        for position, i, _ in sorted(remove, reverse=True):
            del commands[position][i]
        logger.info(f'접속점의 {before[last][2]}역을 하나로 합쳤습니다.')

    def _check_stations(self):
        stations = self._stations(self.commands)
        lonely = [s[2] for s, following in zip(stations, [*stations[1:], (0, 0, '')])
                  if s[2] is not None and following[2] is not None]
        if lonely:
            self.warnings.append('정차 위치(.Stop)가 없는 역: ' + ', '.join(lonely[:10]))
