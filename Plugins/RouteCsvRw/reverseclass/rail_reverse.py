from Plugins.RouteCsvRw.reverseclass.context import ReverseContext, number


class RailReverse:
    """레일 위치와 종류. 값이 바뀌는 지점에서만 .Rail / .RailEnd / .RailType 을 적는다."""

    @staticmethod
    def reverse(ctx: ReverseContext):
        keys = sorted({key for k in range(ctx.node_count) for key in ctx.node_block(k).Rails})
        for key in keys:
            if key == 0:
                RailReverse._reverse_main_rail_type(ctx)
            else:
                RailReverse._reverse_rail(ctx, key)

    @staticmethod
    def _rail_type(block, key: int) -> int:
        return block.RailType[key] if key < len(block.RailType) else 0

    @staticmethod
    def _started(block, key: int) -> bool:
        return block is not None and key in block.Rails and block.Rails[key].RailStarted

    @staticmethod
    def _reverse_main_rail_type(ctx: ReverseContext):
        previous = 0
        for k in range(ctx.node_count - 1):
            rail_type = RailReverse._rail_type(ctx.segment_block(k), 0)
            if rail_type != previous:
                ctx.add(ctx.position(k), f'.RailType 0;{rail_type}')
                previous = rail_type

    @staticmethod
    def _reverse_rail(ctx: ReverseContext, key: int):
        previous = None  # 직전 .Rail 이 적은 (x, y, 종류)
        for k in range(ctx.node_count):
            segment = ctx.segment_block(k)
            arriving = k > 0 and RailReverse._started(ctx.node_block(k), key)
            leaving = RailReverse._started(segment, key)
            rail = ctx.node_block(k).Rails.get(key)
            if rail is None or not (arriving or leaving):
                continue
            position = ctx.position(k)
            # 정방향에서 이 노드를 떠나는 위치(RailStart)가 역방향에서는 도착 위치,
            # 정방향 도착 위치(RailEnd)가 역방향 출발 위치가 된다.
            end = (number(-rail.RailStart.x), number(rail.RailStart.y))
            start = (number(-rail.RailEnd.x), number(rail.RailEnd.y))
            if arriving and (not leaving or start != end):
                ctx.add(position, f'.RailEnd {key};{end[0]};{end[1]}')
                previous = None
            if leaving:
                state = (*start, RailReverse._rail_type(segment, key))
                cant = -segment.Rails[key].CurveCant * 1000.0
                if state != previous or cant != 0.0:
                    suffix = f';{number(cant)}' if cant != 0.0 else ''
                    ctx.add(position, f'.Rail {key};{state[0]};{state[1]};{state[2]}{suffix}')
                    previous = state
