from Plugins.RouteCsvRw.reverseclass.context import number


class CreateRouteFILE:
    @staticmethod
    def save_csv(header: list[str], commands: dict[float, list[str]], file_path: str):
        """측점 순으로 정렬해 CSV 로 저장. BOM 을 붙여 한글이 있어도 인코딩이 확실하게 한다."""
        with open(file_path, 'w', encoding='utf-8-sig') as f:
            f.write('\n'.join(header) + '\nWith Track\n')
            for track_position in sorted(commands):
                f.write(',\n'.join([number(track_position), *commands[track_position]]) + '\n')
