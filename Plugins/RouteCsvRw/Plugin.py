import os
import random

from OpenBveApi.System.TextEncoding import TextEncoding
from loggermodule import logger
from RouteManager2.CurrentRoute import CurrentRoute
from TrainManager.TrainManager import TrainManagerBase
from OpenBveApi.Routes.RouteInterface import RouteInterface
from OpenBveApi.System.BaseOptions import BaseOptions
from OpenBveApi.System.Path import Path
import time


def detect_encoding(path):
    return TextEncoding.get_system_encoding_from_file(path)


class Plugin(RouteInterface):
    CurrentHost: 'HostInterface' = None
    CurrentRoute: CurrentRoute = None
    RandomNumberGenerator: random.Random = random.Random()
    FileSystem: 'FileSystem' = None
    CurrentOptions: BaseOptions = None
    TrainManager: TrainManagerBase = None

    def __init__(self):
        super().__init__()
        self.MissingIncludes = []  # (파일, 포함한 파일, 행)

    def load(self, host: 'HostInterface', file_system: 'FileSystem', options: BaseOptions,
             train_manager_reference: object):
        Plugin.CurrentHost = host
        Plugin.FileSystem = file_system
        Plugin.CurrentOptions = options

        # Check if train_manager_reference is of type TrainManagerBase
        if isinstance(train_manager_reference, TrainManagerBase):
            Plugin.TrainManager = train_manager_reference

        # Set TrainDownloadLocation to an empty string
        Plugin.CurrentOptions.TrainDownloadLocation = ""

    def CanLoadRoute(self, path: str, encoding=None) -> bool:
        self.LastException = None
        self.route_encoding = None
        if not path or not os.path.isfile(path) or not path.lower().endswith(('.csv', '.rw')):
            return False
        try:
            lines, self.route_encoding = TextEncoding.read_lines(path, encoding)
            if path.lower().endswith('.csv'):
                return not any('meshbuilder' in line.lower() for line in lines[:30])
            return True
        except (OSError, UnicodeError, LookupError) as ex:
            self.LastException = ex
            logger.error('Route encoding validation failed: %s', ex)
            return False

    def LoadRoute(self, path: str, encoding: str, train_path: str,
                  object_path: str, sound_path: str,
                  preview_only: bool, route: object) -> bool:
        Plugin.CurrentOptions.TrainDownloadLocation = ''

        self.LastException = None
        self.Cancel = False
        self.CurrentProgress = 0.0
        self.IsLoading = True
        Plugin.CurrentRoute = route
        self._owned_route = route

        try:
            logger.info(f"Loading route file: {path}")
            logger.info(f"INFO: Route file hash {Path.get_checksum(path)}")
            if encoding is None:
                encoding = TextEncoding.get_system_encoding_from_file(path)
            logger.info(f'Encoding: {encoding}')
            isrw = path.lower().endswith(".rw")
            logger.info(f"Route file format is: {'RW' if isrw else 'CSV'}")
            from .CsvRwRouteParser import Parser
            parser = Parser()
            parser.parse_route(path, isrw, encoding,
                               train_path, object_path, sound_path,
                               preview_only, self)
            if self.Cancel:
                self.LastException = RuntimeError("루트 로딩 취소")
                return False
            self.CurrentProgress = 1.0
            return True
        except Exception as ex:
            self.LastException = ex
            logger.exception("Route loading failed: %s", path)
            return False
        finally:
            self.IsLoading = False

    def Unload(self):
        self.Cancel = True
        while self.IsLoading:
            time.sleep(0.1)
        owned = getattr(self, "_owned_route", None)
        if owned is not None and Plugin.CurrentRoute is owned:
            Plugin.CurrentRoute = None
        self._owned_route = None
