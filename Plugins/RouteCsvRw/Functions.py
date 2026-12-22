from OpenBveApi.Math.Math import NumberFormats
from Plugins.RouteCsvRw.Structures.Expression import Expression
from loggermodule import logger
import math


class Parser4:
    def __init__(self):
        super().__init__()  # 💡 중요!

    def split_arguments(self, argument_sequence: str) -> list[str]:
        arguments = []
        a = 0
        for k in range(len(argument_sequence)):
            if (self.IsRW and argument_sequence[k] == ',') or argument_sequence[k] == ';':
                arguments.append(argument_sequence[a:k].strip())
                a = k + 1
        if len(argument_sequence) - a > 0:
            arguments.append(argument_sequence[a:].strip())

        return arguments

    @staticmethod
    def find_indices(command: str, expression: Expression) -> tuple[list[int], str]:
        command_indices = [0, 0]

        if command and command.endswith(")"):
            for k in range(len(command) - 2, -1, -1):
                if k >= len(command):  # 안전 확인
                    continue
                if command[k] == '(':
                    indices = command[k + 1: -1].lstrip()
                    command = command[:k].rstrip()
                    h = indices.find(";")
                    if h >= 0:
                        a = indices[:h].rstrip()
                        b = indices[h + 1:].lstrip()

                        success_a, val_a = NumberFormats.try_parse_int_vb6(a)
                        if a and not success_a:
                            logger.error(
                                f"Invalid first index at line {expression.Line}, column {expression.Column} in file {expression.File}")
                            command = ''
                        else:
                            command_indices[0] = val_a

                        success_b, val_b = NumberFormats.try_parse_int_vb6(b)
                        if b and not success_b:
                            logger.error(
                                f"Invalid second index at line {expression.Line}, column {expression.Column} in file {expression.File}")
                            command = ''
                        else:
                            command_indices[1] = val_b
                    else:
                        success, val = NumberFormats.try_parse_int_vb6(indices)
                        if indices and not success:
                            if indices.lower() != 'c' or command.lower() != 'route.comment':
                                logger.error(
                                    f"Invalid index appeared at line {expression.Line}, column {expression.Column} in file {expression.File}")
                                command = ''
                        else:
                            command_indices[0] = val
                    break

        return command_indices, command

    @staticmethod
    def try_parse_time(expression: str):
        """BVE 시각 HH.MMSS (또는 HH:MMSS, HH.MM.SS) 를 초로 변환. 예: 10.3015 = 10시 30분 15초"""
        expression = NumberFormats.trim_inside(expression)
        i = expression.find('.')
        if i == -1:
            i = expression.find(':')
        hours, rest = (expression, '') if i == -1 else (expression[:i], expression[i + 1:])
        try:
            h = int(hours)
        except ValueError:
            return False, 0.0
        if i == -1:
            return True, h * 3600.0
        # HH.MM.SS, HH:MM:SS 형식 허용
        if len(rest) > 2 and rest[2] in '.:':
            rest = rest[:2] + rest[3:]
        if len(rest) > 4:
            logger.warning('A maximum of 4 digits of precision are supported in TIME values')
        minutes, seconds = rest[:2], rest[2:4]
        if not minutes.isdecimal() or (seconds and not seconds.isdecimal()):
            return False, 0.0
        return True, h * 3600.0 + int(minutes) * 60.0 + int(seconds or 0)

    @staticmethod
    def normalize(x: float, y: float):
        t = x * x + y * y
        if t != 0.0:
            t = 1.0 / math.sqrt(t)
            x *= t
            y *= t
        return x, y
