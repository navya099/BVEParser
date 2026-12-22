import os

from OpenBveApi.Routes.StaticBackground import StaticBackground
from Plugins.RouteCsvRw.Namespaces.NonTrack.StructureCommands import StructureCommand
from Plugins.RouteCsvRw.RouteData import RouteData
from Plugins.RouteCsvRw.Structures.Expression import Expression
from loggermodule import logger
from OpenBveApi.System.Path import Path
from Plugins.RouteCsvRw.ObjectDictionary import ObjectDictionary
from OpenBveApi.Routes.ObjectDisposalMode import ObjectDisposalMode


class Parser10:
    def __init__(self):
        super().__init__()

    def parse_structure_command(self, command: StructureCommand, arguments: list[str], command_indices: list[int]
                                , filename: str, encoding: str, expression: Expression, data: RouteData
                                , preview_only: bool):
        match command:
            case StructureCommand.Rail:
                if command_indices[0] < 0:
                    logger.error(f'RailStructureIndex is expected to be non-negative in {command} at line '
                                 f'{expression.Line}, column {expression.Column} in file {expression.File}')
                else:

                    if len(arguments) < 1:
                        logger.error(f'{command} is expected to have one argument at line '
                                     f'{expression.Line}, column {expression.Column} in file {expression.File}')
                    elif Path.contains_invalid_chars(arguments[0]):
                        logger.error(f'FileName {arguments[0]} contains illegal characters in {command} at line '
                                     f'{expression.Line}, column {expression.Column} in file {expression.File}')
                    else:
                        f = arguments[0]
                        success, f = self.locate_object(f, self.ObjectPath)
                        if not success:
                            logger.error(f'FileName {f} not found in{command} at line '
                                         f'{expression.Line}, column {expression.Column} in file {expression.File}')
                            self.missingObjectCount += 1
                        else:
                            if not preview_only:
                                # result, obj = self.Plugin.CurrentHost.LoadObject(f, encoding)
                                obj = [f]
                                if obj is not None:
                                    data.Structure.RailObjects.Add(command_indices[0], obj, 'RailStructure')
                            else:
                                self.railtypeCount += 1
            case (StructureCommand.WallL | StructureCommand.WallR |
                  StructureCommand.DikeL | StructureCommand.DikeR |
                  StructureCommand.FormL | StructureCommand.FormR |
                  StructureCommand.FormCL | StructureCommand.FormCR |
                  StructureCommand.RoofL | StructureCommand.RoofR |
                  StructureCommand.RoofCL | StructureCommand.RoofCR):
                if preview_only:
                    return
                index = command_indices[0]
                if index < 0 or not arguments or Path.contains_invalid_chars(arguments[0]):
                    logger.error(f'Invalid structure declaration: {command.name}({index})')
                    return
                if index == 0 and command in (StructureCommand.RoofL, StructureCommand.RoofR,
                                              StructureCommand.RoofCL, StructureCommand.RoofCR):
                    # Track.Form 에서 지붕 0 은 '지붕 없음' 이므로 원본과 같이 1 로 옮긴다
                    if not self.IsRW:
                        logger.error(f'RoofStructureIndex was omitted or is 0 in {command.name}')
                    index = 1
                success, path = self.locate_object(arguments[0], self.ObjectPath)
                if success:
                    getattr(data.Structure, command.name).Add(index, path, command.name)
                else:
                    self.missingObjectCount += 1
                    logger.error(f'Object not found: {arguments[0]} ({command.name})')
            case StructureCommand.Pole:
                if not preview_only:
                    if command_indices[0] < 0:
                        logger.error(f'AdditionalRailsCovered is expected to be non-negative in {command} at line '
                                     f'{expression.Line}, column {expression.Column} in file {expression.File}')

                    elif command_indices[1] < 0:
                        logger.error(f'PoleStructureIndex is expected to be non-negative in {command} at line '
                                     f'{expression.Line}, column {expression.Column} in file {expression.File}')
                    else:
                        if len(arguments) < 1:
                            logger.error(f'{command} is expected to have one argument at line '
                                         f'{expression.Line}, column {expression.Column} in file {expression.File}')

                        elif Path.contains_invalid_chars(arguments[0]):
                            logger.error(f'FileName {arguments[0]} contains illegal characters in {command} at line '
                                         f'{expression.Line}, column {expression.Column} in file {expression.File}')
                        else:
                            if command_indices[0] not in data.Structure.Poles:
                                data.Structure.Poles.Add(command_indices[0], ObjectDictionary())
                            f = arguments[0]
                            success, f = self.locate_object(f, self.ObjectPath)
                            if not success:
                                logger.error(f'FileName {f} not found in{command} at line '
                                             f'{expression.Line}, column {expression.Column} in file {expression.File}')
                                self.missingObjectCount += 1
                            else:
                                #success, obj = self.Plugin.CurrentHost.LoadObject(f, encoding)
                                obj = [f]
                                overwrite_default = True if command_indices[1] >= 0 and command_indices[1] >= 3 else False
                                data.Structure.Poles[command_indices[0]].Add(command_indices[1], obj, overwrite_default)

            case StructureCommand.Ground:
                if not preview_only:
                    if command_indices[0] < 0:
                        logger.error(
                            f"GroundStructureIndex is expected to be non-negative "
                            f"in {command} at line {expression.Line}, column {expression.Column} in file {expression.File}"
                        )
                    else:
                        if len(arguments) < 1:
                            logger.error(
                                f"{command} is expected to have one argument "
                                f"at line {expression.Line}, column {expression.Column} in file {expression.File}"
                            )
                        elif Path.contains_invalid_chars(arguments[0]):
                            logger.error(
                                f"FileName {arguments[0]} contains illegal characters "
                                f"in {command} at line {expression.Line}, column {expression.Column} in file {expression.File}"
                            )
                        else:
                            f = arguments[0]
                            success, f = self.locate_object(f, self.ObjectPath)
                            if not success:
                                logger.error(
                                    f"FileName {f} not found in {command} "
                                    f"at line {expression.Line}, column {expression.Column} in file {expression.File}"
                                )
                            else:
                                obj = f
                                if obj is not None:
                                    data.Structure.Ground.Add(command_indices[0], obj, "GroundStructure")

            case StructureCommand.Object | StructureCommand.FreeObj:
                if command == StructureCommand.Object:
                    self.IsHmmsim = True
                    self.Plugin.CurrentOptions.ObjectDisposalMode = ObjectDisposalMode.Accurate

                if command_indices[0] < 0:
                    logger.error(f'FreeObjStructureIndex is expected to be non-negative in {command} at line '
                                 f'{expression.Line}, column {expression.Column} in file {expression.File}')
                else:
                    if len(arguments) < 1:
                        logger.error(f'{command} is expected to have one argument at line '
                                     f'{expression.Line}, column {expression.Column} in file {expression.File}')

                    elif Path.contains_invalid_chars(arguments[0]):
                        logger.error(f'FileName {arguments[0]} contains illegal characters in {command} at line '
                                     f'{expression.Line}, column {expression.Column} in file {expression.File}')
                    else:
                        f = arguments[0]
                        success, f = self.locate_object(f, self.ObjectPath)
                        if not success:
                            logger.error(f'FileName {f} not found in{command} at line '
                                         f'{expression.Line}, column {expression.Column} in file {expression.File}')
                            self.missingObjectCount += 1
                        else:
                            # obj = self.Plugin.CurrentHost.LoadObject(f, encoding)
                            obj = f
                            if obj is not None:
                                data.Structure.FreeObjects.Add(command_indices[0], obj, 'FreeObject')
                            else:
                                self.freeObjCount += 1

            case StructureCommand.Background | StructureCommand.Back:
                if not preview_only:
                    if command_indices[0] < 0:
                        logger.error(
                            f"BackgroundTextureIndex is expected to be non-negative "
                            f"at line {expression.Line}, column {expression.Column} in file {expression.File}"
                        )
                    elif len(arguments) < 1:
                        logger.error(
                            f"{command} is expected to have one argument "
                            f"at line {expression.Line}, column {expression.Column} in file {expression.File}"
                        )
                    else:
                        if Path.contains_invalid_chars(arguments[0]):
                            logger.error(
                                f"FileName {arguments[0]} contains illegal characters "
                                f"in {command} at line {expression.Line}, column {expression.Column} in file {expression.File}"
                            )
                        else:
                            # Backgrounds dict 초기화
                            if command_indices[0] not in data.Backgrounds:
                                # 파이선에서는 필요 없어서 StaticBackground 객체 주석
                                #data.Backgrounds[command_indices[0]] = StaticBackground(None, 6, False, self.Plugin.CurrentOptions.ViewingDistance, time=0.0, vao=None)
                                pass
                            f = Path.resolve_reference(self.ObjectPath, arguments[0])

                            # Uchibo 호환성 처리
                            if not os.path.exists(f) and arguments[0].lower() in ("back_mt.bmp", "back_mthigh.bmp", "bg_fine.bmp"):
                                pass
                                #파이선에서는 필요 없어서 주석
                                #f = os.path.join(self.Plugin.FileSystem.get_data_folder("Compatibility"), "Uchibo", "Back_Mt.png")

                            # BveTs 호환성 처리
                            if not os.path.exists(f) and self.Plugin.CurrentOptions.EnableBveTsHacks:
                                if arguments[0].lower().startswith("midland suburban line"):
                                    arguments[0] = "Midland Suburban Line Objects" + arguments[0][21:]
                                    f = Path.resolve_reference(self.ObjectPath, arguments[0])
                                elif command_indices[0] == 0:
                                    pass
                                    #파이선에서는 필요 없어서 주석
                                    #f = 'os.path.join(self.Plugin.file_system.get_data_folder("Compatibility"),"Uchibo", "Back_Mt.png")'

                            if not os.path.exists(f):
                                logger.error(
                                    f"FileName {f} not found in {command} "
                                    f"at line {expression.Line}, column {expression.Column} in file {expression.File}"
                                )
                            else:
                                #xml 객체 처리이지만 파이선에서는 필요 없음
                                if f.lower().endswith(".xml"):
                                    try:
                                        h = f
                                        data.Backgrounds[command_indices[0]] = h
                                    except Exception:
                                        logger.error(
                                            f"{f} is not a valid background XML in {command} "
                                            f"at line {expression.Line}, column {expression.Column} in file {expression.File}"
                                        )
                                else:
                                    #파이선에서는 검증과정 필요 없이 곧바로 딕셔너리에 f를 집어넣으면 됨
                                    data.Backgrounds[command_indices[0]] = f

                                    """파이선에서는 필요없어서 주석처리
                                    b = data.Backgrounds.get(command_indices[0])
                                    if isinstance(b, StaticBackground):
                                        b.texture = plugin.current_host.register_texture(
                                            f, TextureParameters(None, None)
                                        )
                                        
                                    """