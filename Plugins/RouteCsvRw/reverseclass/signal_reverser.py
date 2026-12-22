import math

from Plugins.RouteCsvRw.reverseclass.context import ReverseContext, number


class SignalReverser:
    """속도 제한. 신호와 구간(Section)은 방향에 따라 설계가 달라져 변환하지 않는다."""

    @staticmethod
    def reverse(ctx: ReverseContext):
        limits = [limit for block in ctx.data.Blocks[ctx.first:ctx.last + 1] for limit in block.Limits]
        if not limits:
            return
        # 정방향 제한 j 는 다음 제한 위치까지 유효하므로, 역방향에서는 그 위치에서 시작한다.
        ends = [limit.TrackPosition for limit in limits[1:]] + [ctx.length]
        for limit, end in reversed(list(zip(limits, ends))):
            if end == limit.TrackPosition:
                continue  # 같은 측점에서 바로 덮어쓴 제한
            speed = 0.0 if math.isinf(limit.speed) else limit.speed * 3.6
            ctx.add(ctx.mirror(end), f'.Limit {number(speed)};{-limit.direction};{-limit.cource}')
        if limits[0].TrackPosition > ctx.first * ctx.interval:
            ctx.add(ctx.mirror(limits[0].TrackPosition), '.Limit 0;0;0')
