"""Shared route loading and export service. No GUI dependencies here."""
import logging
import functools
import gc
import os
import threading
from pathlib import Path

from RouteViewer.System.Host import Host
from OpenBveApi.System.BaseOptions import BaseOptions
from Plugins.RouteCsvRw.Plugin import Plugin
from RouteManager2.CurrentRoute import CurrentRoute
from OpenBveApi.System.TextEncoding import TextEncoding
from OpenBveApi.System.Path import Path as BVEPath

logger = logging.getLogger(__name__)


def _pause_gc(method):
    """큰 루트는 객체가 수백만 개라 순환 GC 검사가 시간의 절반을 차지한다. 작업 중에만 멈춘다."""
    @functools.wraps(method)
    def wrapper(*args, **kwargs):
        enabled = gc.isenabled()
        gc.disable()
        try:
            return method(*args, **kwargs)
        finally:
            if enabled:
                gc.enable()
    return wrapper


@_pause_gc
def join_routes(join_file, output_dir, *, encoding=None, progress_callback=None):
    """루트들을 이어 output_dir/route_joined.csv 로 저장. (성공, 오류, 경고 목록)

    join_file: 결합 파일 이름이나 route_join.Piece 목록"""
    from Plugins.RouteCsvRw.network.route_join import RouteJoiner, read_join_file
    try:
        if not output_dir:
            return False, "저장 경로가 지정되지 않았습니다.", []
        pieces = (join_file if isinstance(join_file, list)
                  else read_join_file(os.path.expanduser(os.fspath(join_file))))
        joiner = RouteJoiner(pieces, encoding)
        output_dir = os.path.abspath(os.path.expanduser(os.fspath(output_dir)))
        os.makedirs(output_dir, exist_ok=True)
        joiner.save(os.path.join(output_dir, "route_joined.csv"), progress_callback)
        return True, None, joiner.warnings
    except Exception as ex:
        logger.exception("루트 결합 오류")
        return False, str(ex) or type(ex).__name__, []


class RouteLoader:
    """One route per instance. Call close() after loading/exporting."""

    def __init__(self, path: str, *, encoding=None, reverse=False, preview_only=False,
                 reverse_path=None, forward_path=None):
        """reverse: export() 때 역방향 루트 CSV 도 만든다. preview_only: 구조물 없이 선형만 읽는다.
        reverse_path: 역방향 열차가 달릴 선로. 'route', '측점:레일,...' 또는 파일 이름
        forward_path: 정방향 열차가 달릴 선로 (형식은 같다). export() 때 그 선로가 0번 레일인 루트를 만든다"""
        reverse = bool(reverse or reverse_path)
        if forward_path and preview_only:
            raise ValueError("선로를 바꾼 루트 생성은 미리보기 모드와 함께 사용할 수 없습니다.")
        if reverse and preview_only:
            raise ValueError("역방향 루트 생성은 미리보기 모드와 함께 사용할 수 없습니다.")
        self.path = os.path.abspath(os.path.expanduser(os.fspath(path)))
        self.requested_encoding = encoding
        self.reverse = reverse
        self.reverse_path = reverse_path
        self.reverse_warnings: list[str] = []
        self.forward_path = forward_path
        self.forward_warnings: list[str] = []
        self.preview_only = preview_only
        self.encoding = None
        self.object_path = ""
        self.plugin = Plugin()
        self.plugin.CurrentProgress = 0.0
        self.current_route = CurrentRoute()
        self.host = Host()
        self.options = BaseOptions()
        self._started = False
        self._plugin_active = False
        self._loaded = False
        self._closed = False

    @_pause_gc
    def load(self, progress_callback=None):
        """Return (success, error). Callback may run on a worker thread."""
        if self._started or self._closed:
            return False, "이미 사용한 로더입니다. 새 RouteLoader를 생성하세요."
        self._started = True
        stop = threading.Event()
        monitor = None
        last = -1

        def report(percent):
            nonlocal last
            if progress_callback is None or percent <= last:
                return
            last = percent
            try:
                progress_callback(percent)
            except Exception:
                logger.exception("진행률 콜백 오류")

        def poll():
            while not stop.is_set():
                try:
                    percent = max(0, min(99, int(self.plugin.CurrentProgress * 100)))
                    report(percent)
                except (TypeError, ValueError, OverflowError):
                    pass
                stop.wait(0.1)

        try:
            report(0)
            if not os.path.isfile(self.path):
                return False, f"루트 파일이 없습니다: {self.path}"
            self._plugin_active = True
            self.plugin.load(self.host, None, self.options, None)
            valid = (self.plugin.CanLoadRoute(self.path, self.requested_encoding)
                     if self.requested_encoding else self.plugin.CanLoadRoute(self.path))
            if not valid:
                return False, str(getattr(self.plugin, 'LastException', None) or "유효하지 않은 루트 파일입니다.")
            self.encoding = getattr(self.plugin, 'route_encoding', None) or TextEncoding.get_system_encoding_from_file(self.path)
            self.object_path = BVEPath.resolve_reference(self.get_railway_folder(self.path), "Object")
            if progress_callback is not None:
                monitor = threading.Thread(target=poll, name="BVE-progress", daemon=True)
                monitor.start()
            self._loaded = bool(self.plugin.LoadRoute(
                self.path, self.encoding, '', self.object_path, '', self.preview_only, self.current_route
            ))
            return self._loaded, None if self._loaded else str(getattr(self.plugin, "LastException", None) or "루트 로딩 실패")
        except Exception as ex:
            logger.exception("루트 로딩 오류")
            return False, str(ex) or type(ex).__name__
        finally:
            stop.set()
            if monitor is not None and monitor.ident is not None:
                monitor.join()
            if self._loaded:
                report(100)
            else:
                self.close()

    @property
    def warnings(self) -> list[str]:
        """읽지 못해 결과에서 빠진 $Include 목록 (중복 제거)"""
        folder = os.path.dirname(self.path) + os.sep
        return list(dict.fromkeys(
            f"{name} ({source.removeprefix(folder)} {line}행)"
            for name, source, line in self.plugin.MissingIncludes))

    @_pause_gc
    def export(self, output_dir, *, dxf_detail=False):
        """Export the loaded route using the original BVEExporter contract."""
        if not self._loaded or self._closed:
            return False, "먼저 루트를 정상적으로 로딩해야 합니다."
        if not output_dir:
            return False, "저장 경로가 지정되지 않았습니다."
        try:
            route_data = getattr(self.current_route, "route_data", None)
            if route_data is None:
                return False, "데이터(ParsedData)를 찾을 수 없습니다."
            output_dir = os.path.abspath(os.path.expanduser(os.fspath(output_dir)))
            os.makedirs(output_dir, exist_ok=True)
            # Lazy import: parsing-only mode does not require the exporter.
            from expor_module.exporter import BVEExporter
            exporter = BVEExporter(output_dir=output_dir)
            if dxf_detail:
                from expor_module.writers import DEFAULT_FORMATS
                result = exporter.extract_and_save(route_data, self.current_route,
                    formats=(*DEFAULT_FORMATS, "dxf_detail"))
            else:
                result = exporter.extract_and_save(route_data, self.current_route)
            if not result:
                return False, "데이터 추출 실패"
            if self.forward_path:
                from Plugins.RouteCsvRw.network.forward_route import ForwardRouteWriter
                writer = ForwardRouteWriter(route_data, self.current_route, self.object_path, self.forward_path)
                writer.save(os.path.join(output_dir, "route_rerouted.csv"))
                self.forward_warnings = writer.warnings
            if self.reverse:
                from Plugins.RouteCsvRw.reverseclass.reverseroute import RouteReverser
                reverser = RouteReverser(route_data, self.current_route, self.object_path, self.reverse_path)
                reverser.save(os.path.join(output_dir, "route_reversed.csv"))
                self.reverse_warnings = reverser.warnings
            return True, None
        except Exception as ex:
            logger.exception("데이터 추출 오류")
            return False, str(ex) or type(ex).__name__

    def close(self):
        """Release the plugin once, after export (or after a failed load)."""
        if self._closed:
            return
        self._closed = True
        if self._plugin_active:
            self._plugin_active = False
            try:
                self.plugin.Unload()
            except Exception:
                logger.exception("플러그인 종료 오류")

    @staticmethod
    def get_railway_folder(route_file: str) -> str:
        folder = Path(os.path.abspath(os.path.expanduser(os.fspath(route_file)))).parent
        ancestors = (folder, *folder.parents)
        # First prefer an actual Railway ancestor or an alternate root with Route/Object.
        for candidate in ancestors:
            if candidate.name.casefold() == "railway" or (
                os.path.isdir(BVEPath.resolve_reference(candidate, "Route")) and
                os.path.isdir(BVEPath.resolve_reference(candidate, "Object"))
            ):
                return str(candidate)
        # Then try a nearby sibling Railway directory, as in the original loader.
        for candidate in ancestors:
            railway = BVEPath.resolve_reference(candidate, "Railway")
            if os.path.isdir(BVEPath.resolve_reference(railway, "Object")):
                return str(railway)
        # Preserve fallback for routes outside a standard Railway tree.
        return str(folder)
