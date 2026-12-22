import math

from Plugins.RouteCsvRw.reverseclass.context import ReverseContext, number


class AlignmentReverse:
    """본선 선형(곡선, 캔트, 구배, 꺾임)과 지면 높이"""

    @staticmethod
    def reverse(ctx: ReverseContext):
        previous_curve = previous_pitch = None
        for k in range(ctx.node_count):
            block = ctx.segment_block(k)
            curve, pitch = ('0', '0'), '0'
            if block is not None:
                state = block.CurrentTrackState
                # 부호 없는 캔트 모드에서는 파서가 반경 부호를 붙이므로 크기만 적는다.
                # 부호 있는 모드에서 곡선 캔트는 곡선 안쪽 기준이라 뒤집어도 값이 같다.
                cant = state.CurveCant * 1000.0
                if state.CurveRadius != 0.0:
                    cant *= math.copysign(1.0, state.CurveRadius)
                else:
                    cant *= ctx.sign
                curve = (number(ctx.sign * state.CurveRadius), number(cant))
                pitch = number(ctx.sign * block.Pitch * 1000.0)
            if curve != previous_curve:
                ctx.add(ctx.position(k), f'.Curve {curve[0]};{curve[1]}')
                previous_curve = curve
            if pitch != previous_pitch:
                ctx.add(ctx.position(k), f'.Pitch {pitch}')
                previous_pitch = pitch
            turn = ctx.node_block(k).Turn
            if turn != 0.0:
                ctx.add(ctx.position(k), f'.Turn {number(ctx.sign * turn)}')
        AlignmentReverse._reverse_height(ctx)

    @staticmethod
    def _reverse_height(ctx: ReverseContext):
        """높이는 측점 사이에서 선형 보간되므로 기울기가 바뀌는 곳만 적는다."""
        heights = [ctx.node_block(k).Height for k in range(ctx.node_count)]
        for k, height in enumerate(heights):
            if math.isnan(height):
                continue
            if 0 < k < len(heights) - 1:
                bend = heights[k - 1] - 2.0 * height + heights[k + 1]
                if abs(bend) < 1e-9:
                    continue
            ctx.add(ctx.position(k), f'.Height {number(height)}')
