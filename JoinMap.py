"""루트 결합 창의 지도. 노선들을 접속점에서 맞춘 자리에 겹쳐 그린다."""
import math
import tkinter as tk

import numpy as np

COLORS = ("#1f6fd1", "#d1541f", "#2a9148", "#8a3fc0", "#b8860b", "#0f8f9c")
_FAINT = ("#b9d2f1", "#f1c8b6", "#bfe0c8", "#dcc6ec", "#e8d9ab", "#b5dde1")
_DETAIL = 12.0  # m/px. 이보다 넓게 보면 옆 선로를 그리지 않는다
_NAMES = 60.0  # m/px. 이보다 넓게 보면 통과역 이름을 줄인다


class JoinMap(tk.Canvas):
    def __init__(self, parent, on_pick, on_hover):
        """on_pick(노선, 측점, 레일, event): 선로를 눌렀을 때. on_hover(글): 마우스 아래의 선로"""
        super().__init__(parent, background="white", highlightthickness=1, highlightbackground="#b0b0b0")
        self.on_pick, self.on_hover = on_pick, on_hover
        self.scale_m, self.center = 100.0, (0.0, 0.0)  # m/px, 화면 가운데의 좌표
        self.layers, self.marks, self.labels = [], [], []
        self._drag = self._moved = self._pending = None
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._move)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Motion>", self._hover)
        self.bind("<MouseWheel>", lambda e: self._zoom(e, 0.8 if e.delta > 0 else 1.25))
        self.bind("<Button-4>", lambda e: self._zoom(e, 0.8))
        self.bind("<Button-5>", lambda e: self._zoom(e, 1.25))

    # ---- 내용 ----
    def show(self, project, paths):
        """paths: 노선마다 [(시작 측점, 끝 측점, 레일)] 또는 None"""
        self.layers, self.marks, self.labels = [], [], []
        frames = project.frames()
        for index, (angle, dx, dz) in enumerate(frames):
            sketch = project.legs[index].sketch
            turn = np.array([[math.cos(angle), math.sin(angle)], [-math.sin(angle), math.cos(angle)]])
            start, end = sketch.start @ turn + (dx, dz), sketch.end @ turn + (dx, dz)
            low, high = sorted(project.span(index))
            a, b = sketch.network.node(low), sketch.network.node(high)
            route = np.full((len(start) + 1, 2), np.nan)
            for s, e, rail in (paths[index] or ()):
                n, m, column = sketch.network.node(s), sketch.network.node(e), sketch.network.index[rail]
                route[n:m] = start[n:m, column]
                if m > n:
                    route[m] = end[m - 1, column]
            self.layers.append((index, sketch, start, end, a, b, route))
            for station in project.stations(index):
                node = min(max(sketch.network.node(station.stop), a), b)
                if not np.isnan(route[node, 0]):
                    edit = project.legs[index].edits.get(station.name)
                    calls = station.calls if edit is None or edit.calls is None else edit.calls
                    name = station.name if edit is None or not edit.new_name else edit.new_name
                    self.labels.append((*route[node], name, calls, index))
            for position, rail in project.legs[index].points.items():
                if low <= position <= high and rail in sketch.network.index:
                    x, z, _ = sketch.place(position, rail)
                    x, z = np.array([x, z]) @ turn + (dx, dz)
                    self.marks.append(("point", x, z, f"{position:g}:{rail}", index))
            if index + 1 < len(frames):
                link = project.links[index]
                x, z, _ = sketch.place(link.joint.a, link.pair[0])
                x, z = np.array([x, z]) @ turn + (dx, dz)
                self.marks.append(("joint", x, z, f"접속점 {index + 1}", index))
        self.redraw()

    def fit(self):
        """달리는 경로 전체가 보이게 한다."""
        routes = [layer[6] for layer in self.layers if not np.isnan(layer[6]).all()]
        if routes:
            points = np.concatenate(routes)
            low, high = np.nanmin(points, axis=0), np.nanmax(points, axis=0)
            size = np.maximum(high - low, 100.0)
            self.center = tuple((low + high) / 2.0)
            self.scale_m = max(size[0] / max(self.winfo_width() - 120, 50), size[1] / max(self.winfo_height() - 80, 50))
        self.redraw()

    def look_at_joint(self, index, width=900.0):
        for kind, x, z, _, at in self.marks:
            if kind == "joint" and at == index:
                self.center, self.scale_m = (x, z), width / max(self.winfo_width(), 100)
        self.redraw()

    # ---- 그리기 ----
    def redraw(self):
        """여러 번 불러도 한 번만 그린다."""
        if self._pending is None:
            self._pending = self.after_idle(self._draw)

    def _screen(self, points):
        width, height = self.winfo_width(), self.winfo_height()
        return np.column_stack(((points[:, 0] - self.center[0]) / self.scale_m + width / 2.0,
                                height / 2.0 - (points[:, 1] - self.center[1]) / self.scale_m))

    def _line(self, points, **options):
        """nan 에서 끊어 그린다. 넓게 볼 때는 화면에서 구별되지 않는 점을 솎는다."""
        good = ~np.isnan(points[:, 0])
        edges = np.flatnonzero(np.diff(np.concatenate(([False], good, [False])).astype(int)))
        step = max(1, int(self.scale_m / 25.0))
        for a, b in zip(edges[::2], edges[1::2]):
            if b - a < 2:
                continue
            run = points[a:b]
            keep = np.unique(np.concatenate((np.arange(0, len(run), step), [len(run) - 1])))
            self.create_line(*self._screen(run[keep]).ravel().tolist(), **options)

    def _visible(self, line):
        """화면에 걸친 노드의 [처음, 끝)"""
        half = np.array([self.winfo_width(), self.winfo_height()]) * self.scale_m / 2.0 + 100.0
        inside = np.flatnonzero((np.abs(np.nan_to_num(line, nan=1e12) - self.center) <= half).all(axis=1))
        return (int(inside[0]), int(inside[-1]) + 1) if len(inside) else (0, 0)

    def _draw(self):
        self._pending = None
        self.delete("all")
        if not self.layers:
            self.create_text(self.winfo_width() / 2, self.winfo_height() / 2, justify="center", fill="#666666",
                             text="왼쪽의 '노선 추가' 로 달릴 순서대로 노선을 넣으세요.\n두 노선이 만나는 곳은 자동으로 찾습니다.")
            return
        if self.scale_m < _DETAIL:
            for used in (False, True):  # 달리지 않는 부분을 아래에 깐다
                for index, sketch, start, end, a, b, _ in self.layers:
                    self._draw_rails(index, start, end, a, b, used)
        else:
            for index, sketch, start, end, a, b, route in self.layers:
                zero = sketch.network.index[0]
                self._line(start[:, zero], fill=_FAINT[index % len(_FAINT)], width=1)
        for index, _, _, _, _, _, route in self.layers:
            self._line(route, fill=COLORS[index % len(COLORS)], width=4, capstyle="round")
        self._draw_labels()
        self._draw_ruler()

    def _draw_rails(self, index, start, end, a, b, used):
        half = np.array([self.winfo_width(), self.winfo_height()]) * self.scale_m / 2.0 + 60.0
        with np.errstate(invalid="ignore"):
            near = (np.abs(start - self.center) <= half).all(axis=2)
        near[:a] &= not used
        near[b:] &= not used
        if a < b:
            near[a:b] &= used
        color = COLORS[index % len(COLORS)] if used else _FAINT[index % len(_FAINT)]
        for column in np.flatnonzero(near.any(axis=0)):
            nodes = np.flatnonzero(near[:, column])
            breaks = np.flatnonzero((np.diff(nodes) > 1) | (np.abs(
                end[nodes[:-1], column] - start[nodes[1:], column]).max(axis=1) > 0.3)) if len(nodes) > 1 else []
            for run in np.split(nodes, np.asarray(breaks, int) + 1):
                points = np.vstack((start[run, column], end[run[-1:], column]))
                self.create_line(*self._screen(points).ravel().tolist(), fill=color, width=1)

    def _draw_labels(self):
        width, height = self.winfo_width(), self.winfo_height()
        taken = []

        def free(x, y, text):
            box = (x - 4, y - 9, x + 13 * len(text) + 10, y + 9)
            if any(box[0] < o[2] and o[0] < box[2] and box[1] < o[3] and o[1] < box[3] for o in taken):
                return False
            taken.append(box)
            return True

        for kind, x, z, text, index in self.marks:
            px, py = self._screen(np.array([[x, z]]))[0]
            if not (-50 < px < width + 50 and -50 < py < height + 50):
                continue
            if kind == "joint":
                self.create_oval(px - 8, py - 8, px + 8, py + 8, outline="#c00000", width=3)
                if free(px + 12, py - 14, text):
                    self.create_text(px + 12, py - 14, text=text, anchor="w", fill="#c00000")
            elif self.scale_m < _DETAIL:
                self.create_polygon(px, py - 7, px + 7, py, px, py + 7, px - 7, py, fill="#ffd400", outline="black")
                if free(px + 10, py + 14, text):
                    self.create_text(px + 10, py + 14, text=text, anchor="w")
        for x, z, name, calls, index in sorted(self.labels, key=lambda label: not label[3]):
            px, py = self._screen(np.array([[x, z]]))[0]
            if not (0 < px < width and 0 < py < height) or not calls and self.scale_m > _NAMES:
                continue
            self.create_oval(px - 4, py - 4, px + 4, py + 4, outline="black", fill="black" if calls else "white")
            text = name if calls else f"({name})"
            if free(px + 8, py, text):
                self.create_text(px + 8, py, text=text, anchor="w")

    def _draw_ruler(self):
        length = 10 ** math.floor(math.log10(self.scale_m * 150))
        length *= max(k for k in (1, 2, 5) if k * length <= self.scale_m * 150)
        x, y, size = 15, self.winfo_height() - 15, length / self.scale_m
        self.create_rectangle(x - 6, y - 11, x + size + 60, y + 9, fill="white", outline="")
        self.create_line(x, y, x + size, y, width=3)
        self.create_text(x + size + 6, y, anchor="w", text=f"{length / 1000:g} km" if length >= 1000 else f"{length:g} m")

    # ---- 마우스 ----
    def _press(self, event):
        self._drag, self._moved = (event.x, event.y, self.center), False

    def _move(self, event):
        if self._drag is None:
            return
        x, y, center = self._drag
        if abs(event.x - x) + abs(event.y - y) > 4:
            self._moved = True
        if self._moved:
            self.center = center[0] - (event.x - x) * self.scale_m, center[1] + (event.y - y) * self.scale_m
            self.redraw()

    def _release(self, event):
        clicked, self._drag = self._drag is not None and not self._moved, None
        if clicked:
            found = self.rail_near(event.x, event.y)
            if found:
                self.on_pick(*found, event)

    def _hover(self, event):
        found = self.rail_near(event.x, event.y)
        self.on_hover("" if found is None else
                      f"{self.layers[found[0]][1].title}  측점 {found[1]:g}  {found[2]}번 레일")

    def _zoom(self, event, factor):
        scale = min(max(self.scale_m * factor, 0.02), 2000.0)
        # 마우스가 가리키는 자리는 움직이지 않는다
        dx, dy = event.x - self.winfo_width() / 2.0, self.winfo_height() / 2.0 - event.y
        change = self.scale_m - scale
        self.center = self.center[0] + dx * change, self.center[1] + dy * change
        self.scale_m = scale
        self.redraw()

    def rail_near(self, px, py, reach=8.0):
        """화면 자리에서 가장 가까운 (노선, 측점, 레일). 넓게 볼 때는 고르지 않는다."""
        if self.scale_m >= _DETAIL:
            return None
        at = np.array([self.center[0] + (px - self.winfo_width() / 2.0) * self.scale_m,
                       self.center[1] + (self.winfo_height() / 2.0 - py) * self.scale_m])
        best, limit = None, reach * self.scale_m
        for index, sketch, start, end, a, b, _ in self.layers:
            if a >= b:
                continue
            p, q = start[a:b], end[a:b]
            with np.errstate(invalid="ignore"):
                close = np.argwhere((np.abs(p - at) <= 25.0 * 1.5 + limit).all(axis=2))
            for i, column in close:
                line = q[i, column] - p[i, column]
                along = min(max(float((at - p[i, column]) @ line) / max(float(line @ line), 1e-9), 0.0), 1.0)
                distance = float(np.hypot(*(at - p[i, column] - along * line)))
                if distance < limit:
                    limit = distance
                    best = index, sketch.network.position(a + int(i)), sketch.network.keys[column]
        return best
