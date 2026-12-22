import math

from Plugins.RouteCsvRw.Structures.Route.Form import Form
from Plugins.RouteCsvRw.reverseclass.context import ReverseContext, number

_SIDES = {-1: 'L', 0: 'B', 1: 'R'}


class ObjectReverse:
    """선로변 구조물, 지상물, 지면과 배경. 전주는 Rerouter 가 자유 오브젝트로 바꿔 넘긴다."""

    @staticmethod
    def reverse(ctx: ReverseContext):
        ObjectReverse._reverse_ground(ctx)
        ObjectReverse._reverse_background(ctx)
        ObjectReverse.reverse_track_objects(ctx)

    @staticmethod
    def reverse_track_objects(ctx: ReverseContext):
        """레일을 기준으로 놓이는 것. 정방향 루트를 다시 적을 때도 쓴다."""
        ObjectReverse._reverse_walls(ctx, 'RailWall', '.Wall')
        ObjectReverse._reverse_walls(ctx, 'RailDike', '.Dike')
        ObjectReverse._reverse_forms(ctx)
        ObjectReverse._reverse_cracks(ctx)
        ObjectReverse._reverse_free_objects(ctx)

    @staticmethod
    def _emit_changes(ctx, states, command, end_command):
        """노드별 {레일: 인자} 목록에서 시작, 변경, 종료 지점만 적는다."""
        previous = {}
        for k, state in enumerate(states):
            for key in sorted(previous.keys() - state.keys()):
                ctx.add(ctx.position(k), f'{end_command} {key}', first=True)
            for key, arguments in sorted(state.items()):
                if previous.get(key) != arguments:
                    ctx.add(ctx.position(k), f'{command} {key};{arguments}')
            previous = state

    @staticmethod
    def _laid(ctx, k: int, key: int) -> bool:
        """역방향 블록 k 에 레일이 놓여 있는가. 레일이 없으면 OpenBVE 가 부속물을 그리지 않는다."""
        block = ctx.segment_block(k)
        return key == 0 or (block is not None and key in block.Rails and block.Rails[key].RailStarted)

    @staticmethod
    def _reverse_walls(ctx: ReverseContext, attribute: str, command: str):
        def state(k):
            block = ctx.segment_block(k)
            if block is None:
                return {}
            return {key: f'{_SIDES[ctx.sign * int(wall.direction)]};{wall.object_type}'
                    for key, wall in getattr(block, attribute).items() if wall.exists and ObjectReverse._laid(ctx, k, key)}

        ObjectReverse._emit_changes(ctx, [state(k) for k in range(ctx.node_count)], command, command + 'End')

    @staticmethod
    def _reverse_forms(ctx: ReverseContext):
        left, right = ('L', 'R') if ctx.sign > 0 else ('R', 'L')
        sides = {Form.SecondaryRailL: left, Form.SecondaryRailR: right}
        for k in range(ctx.node_count - 1):
            for form in ctx.segment_block(k).Forms:
                # 상대 레일이 없으면 아무것도 그려지지 않는다. 기준 레일만 없으면 상대 쪽 승강장은 그려진다.
                needed = form.primary_rail if form.secondary_rail < 0 else form.secondary_rail
                if not ObjectReverse._laid(ctx, k, needed):
                    continue
                secondary = sides.get(form.secondary_rail, form.secondary_rail)
                ctx.add(ctx.position(k),
                        f'.Form {form.primary_rail};{secondary};{form.roof_type};{form.form_type}')

    @staticmethod
    def _reverse_cracks(ctx: ReverseContext):
        for k in range(ctx.node_count - 1):
            for crack in ctx.segment_block(k).Cracks:
                ctx.add(ctx.position(k), f'.Crack {crack.primary_rail};{crack.secondary_rail};{crack.crack_type}')

    @staticmethod
    def _reverse_ground(ctx: ReverseContext):
        previous = 0
        for k in range(ctx.node_count - 1):
            cycle = ctx.segment_block(k).Cycle
            ground = cycle[0] if cycle and cycle[0] >= 0 else 0
            if ground != previous:
                ctx.add(ctx.position(k), f'.Ground {ground}')
                previous = ground

    @staticmethod
    def _reverse_background(ctx: ReverseContext):
        # -1 은 '직전 배경 유지' 이므로 정방향 순서로 먼저 풀어 둔다.
        active, backgrounds = 0, []
        for block in ctx.data.Blocks[:ctx.last]:
            if block.Background >= 0:
                active = block.Background
            backgrounds.append(active)
        previous = 0
        for k in range(ctx.node_count - 1):
            background = backgrounds[ctx.last - 1 - k]
            if background != previous:
                ctx.add(ctx.position(k), f'.Back {background}')
                previous = background

    @staticmethod
    def _reverse_free_objects(ctx: ReverseContext):
        for block in ctx.data.Blocks[ctx.first:ctx.last + 1]:
            groups = {-1: block.GroundFreeObj, **block.RailFreeObj}
            for key, objects in groups.items():
                for obj in objects or []:
                    # 진행 방향이 180도 도는 만큼 Yaw 만 돌리면 월드 자세가 유지된다.
                    yaw = (math.degrees(obj.Yaw) + (180.0 if ctx.sign < 0 else 0.0)) % 360.0
                    ctx.add(ctx.mirror(obj.TrackPosition),
                            f'.FreeObj {key};{obj.Type};{number(ctx.sign * obj.Position.x)};{number(obj.Position.y)};'
                            f'{number(yaw)};{number(math.degrees(obj.Pitch))};{number(math.degrees(obj.Roll))}')
