"""루트 결합 창: 노선을 고르면 만나는 곳을 찾아 지도에 보여 주고, 고른 대로 결합한다.

오래 걸리는 일(노선 읽기, 접속점 찾기, 결합)은 작업 스레드에서 하고, 화면은 Tk 스레드에서만 바꾼다.
"""
import logging
import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from JoinMap import COLORS, JoinMap
from Plugins.RouteCsvRw.network.join_project import SURE, JoinProject, Sketch, write_join_file
from Plugins.RouteCsvRw.network.route_join import StationEdit, read_join_file
from RouteLoader import join_routes

logger = logging.getLogger(__name__)


class JoinWindow(tk.Toplevel):
    def __init__(self, parent, encoding=None):
        super().__init__(parent)
        self.title("루트 결합")
        self.geometry("1180x760")
        self.minsize(960, 620)
        self.encoding = encoding
        self.project = JoinProject()
        self.sketches = {}  # 파일 -> Sketch. 같은 노선을 다시 읽지 않는다
        self.paths = []
        self.folder = None
        self.busy = False
        self._events = queue.Queue()
        self._controls = []
        self._build()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.refresh()

    # ---- 화면 ----
    def _build(self):
        bottom = ttk.Frame(self, padding=(8, 4))
        bottom.pack(side="bottom", fill="x")
        self.progress = ttk.Progressbar(bottom, maximum=100, length=220)
        self.progress.pack(side="left")
        self.status = ttk.Label(bottom, text="")
        self.status.pack(side="left", padx=8, fill="x", expand=True)
        for text, command in (("결합하기", self.run_join), ("결합 파일 저장", self.save_file),
                              ("결합 파일 열기", self.open_file)):
            self._button(bottom, text, command).pack(side="right", padx=3)

        panes = ttk.PanedWindow(self, orient="horizontal")
        panes.pack(fill="both", expand=True, padx=6, pady=(6, 0))
        left = ttk.Notebook(panes, width=430)
        right = ttk.Frame(panes)
        panes.add(left, weight=0)
        panes.add(right, weight=1)
        routes, stations = ttk.Frame(left, padding=6), ttk.Frame(left, padding=6)
        left.add(routes, text="노선과 접속점")
        left.add(stations, text="역")
        self._build_routes(routes)
        self._build_joint(routes)
        self._build_ends(routes)
        self._build_stations(stations)

        bar = ttk.Frame(right)
        bar.pack(fill="x")
        self._button(bar, "전체 보기", lambda: self.map.fit()).pack(side="left")
        self._button(bar, "접속점 보기", lambda: self.map.look_at_joint(self.link_index())).pack(side="left", padx=3)
        self.hover = ttk.Label(bar, text="")
        self.hover.pack(side="left", padx=8)
        self.map = JoinMap(right, self._pick, lambda text: self.hover.config(text=text))
        self.map.pack(fill="both", expand=True)
        ttk.Label(right, foreground="#555555",
                  text="휠: 확대, 끌기: 이동. 확대한 뒤 선로를 누르면 그 선로로 지나도록 정할 수 있습니다.").pack(anchor="w")

    def _button(self, parent, text, command, **options):
        button = ttk.Button(parent, text=text, command=command, **options)
        self._controls.append(button)
        return button

    def _build_routes(self, parent):
        box = ttk.LabelFrame(parent, text="1. 달릴 노선 (위에서부터 순서대로)", padding=4)
        box.pack(fill="x")
        self.route_list = ttk.Treeview(box, columns=("span", "way"), height=5, selectmode="browse")
        for column, text, width in (("#0", "노선", 190), ("span", "달리는 측점", 140), ("way", "방향", 60)):
            self.route_list.heading(column, text=text)
            self.route_list.column(column, width=width, stretch=column == "#0")
        for index, color in enumerate(COLORS):
            self.route_list.tag_configure(f"c{index}", foreground=color)
        self.route_list.pack(fill="x")
        row = ttk.Frame(box)
        row.pack(fill="x", pady=(4, 0))
        self._button(row, "노선 추가", self.add_routes).pack(side="left")
        self._button(row, "빼기", self.remove_route, width=5).pack(side="left", padx=2)
        self._button(row, "위로", lambda: self.move_route(-1), width=5).pack(side="left")
        self._button(row, "아래로", lambda: self.move_route(1), width=6).pack(side="left", padx=2)
        row = ttk.Frame(box)
        row.pack(fill="x", pady=(4, 0))
        self._button(row, "선택한 노선만 뒤집기", self.turn_one).pack(side="left")
        self._button(row, "전체 방향 뒤집기", self.turn).pack(side="left", padx=2)

    def _build_joint(self, parent):
        box = ttk.LabelFrame(parent, text="2. 접속점", padding=4)
        box.pack(fill="both", expand=True, pady=6)
        self.link_box = ttk.Combobox(box, state="readonly")
        self.link_box.pack(fill="x")
        self.link_box.bind("<<ComboboxSelected>>", lambda e: self._link_changed(look=True))
        self.choice_list = ttk.Treeview(box, columns=("b", "match", "near"), height=6, selectmode="browse")
        for column, text, width in (("#0", "앞 노선", 90), ("b", "뒤 노선", 110), ("match", "맞는 선로", 75),
                                    ("near", "부근의 역", 115)):
            self.choice_list.heading(column, text=text)
            self.choice_list.column(column, width=width, stretch=column == "near")
        self.choice_list.tag_configure("weak", foreground="#999999")
        self.choice_list.pack(fill="both", expand=True, pady=4)
        self.choice_list.bind("<<TreeviewSelect>>", self._choice_selected)
        row = ttk.Frame(box)
        row.pack(fill="x")
        ttk.Label(row, text="이어 달릴 선로").pack(side="left")
        self.pair_box = ttk.Combobox(row, state="readonly", width=30)
        self.pair_box.pack(side="left", padx=4, fill="x", expand=True)
        self.pair_box.bind("<<ComboboxSelected>>", self._pair_selected)
        row = ttk.Frame(box)
        row.pack(fill="x", pady=(4, 0))
        ttk.Label(row, text="접속점 옮기기").pack(side="left")
        for distance in (-100, -25, 25, 100):
            self._button(row, f"{distance:+d}m", lambda d=distance: self._shift(d), width=6).pack(side="left", padx=1)
        row = ttk.Frame(box)
        row.pack(fill="x", pady=(4, 0))
        ttk.Label(row, text="직접 적기: 앞").pack(side="left")
        self.typed_a, self.typed_b = ttk.Entry(row, width=9), ttk.Entry(row, width=9)
        self.typed_a.pack(side="left", padx=2)
        ttk.Label(row, text="뒤").pack(side="left")
        self.typed_b.pack(side="left", padx=2)
        self.typed_opposite = tk.BooleanVar(self, False)
        ttk.Checkbutton(row, text="측점 반대", variable=self.typed_opposite).pack(side="left")
        self._button(row, "적용", self._typed, width=5).pack(side="right")

    def _build_ends(self, parent):
        box = ttk.LabelFrame(parent, text="3. 출발과 도착 (역을 고르거나 측점을 적습니다)", padding=4)
        box.pack(fill="x")
        self.end_boxes = []
        for row, text in enumerate(("출발", "도착")):
            ttk.Label(box, text=text).grid(row=row, column=0, padx=4)
            entry = ttk.Combobox(box, width=38)
            entry.grid(row=row, column=1, sticky="ew", pady=1)
            entry.bind("<<ComboboxSelected>>", lambda e: self._ends_changed())
            entry.bind("<Return>", lambda e: self._ends_changed())
            entry.bind("<FocusOut>", lambda e: self._ends_changed())
            self.end_boxes.append(entry)
        box.columnconfigure(1, weight=1)

    def _build_stations(self, parent):
        self.station_list = ttk.Treeview(parent, columns=("name", "calls", "stop"), selectmode="browse")
        for column, text, width in (("#0", "노선", 130), ("name", "역", 120), ("calls", "정차", 60),
                                    ("stop", "정차 측점", 80)):
            self.station_list.heading(column, text=text)
            self.station_list.column(column, width=width, stretch=column == "name")
        self.station_list.tag_configure("pass", foreground="#888888")
        self.station_list.pack(fill="both", expand=True)
        self.station_list.bind("<Double-1>", lambda e: self._toggle_station())
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=4)
        self._button(row, "정차/통과 바꾸기", self._toggle_station).pack(side="left")
        self._button(row, "이름", self._rename_station, width=6).pack(side="left", padx=2)
        self._button(row, "정차 측점", self._move_stop, width=9).pack(side="left")
        self._button(row, "원래대로", self._restore_station, width=9).pack(side="right")
        ttk.Label(parent, foreground="#555555", text="역을 두 번 누르면 정차와 통과가 바뀝니다.").pack(anchor="w")

    # ---- 내용을 화면에 ----
    def refresh(self, fit=False, look=None):
        """look: 확대해서 보여 줄 접속점"""
        self.paths, problems = [], []
        for index in range(len(self.project.legs)):
            try:
                self.paths.append(self.project.path(index))
            except ValueError as error:
                self.paths.append(None)
                problems.append(str(error).split('\n')[0])
        selected = self.route_list.focus()
        self.route_list.delete(*self.route_list.get_children())
        for index, leg in enumerate(self.project.legs):
            start, end = self.project.span(index)
            self.route_list.insert("", "end", str(index), text=leg.sketch.title, tags=(f"c{index % len(COLORS)}",),
                                   values=(f"{start:g} → {end:g}", "역방향" if self.project.reverse(index) else "정방향"))
        if selected and self.route_list.exists(selected):
            self.route_list.selection_set(selected)
            self.route_list.focus(selected)
        links = [f"{i + 1}. {a.sketch.title} → {b.sketch.title}"
                 for i, (a, b) in enumerate(zip(self.project.legs, self.project.legs[1:]))]
        at = look if look is not None else self.link_index()
        self.link_box.config(values=links)
        self.link_box.set("")
        if links:
            self.link_box.current(min(max(at, 0), len(links) - 1))
        self._link_changed()
        self._show_ends()
        self._show_stations()
        self.map.show(self.project, self.paths)
        if fit:
            self.map.fit()
        if look is not None:
            self.map.look_at_joint(look)
        if not self.busy:
            missing = [i + 1 for i, link in enumerate(self.project.links) if link.joint is None]
            cut = [name for i in range(len(self.project.links)) for name in self.project.cut_stations(i)]
            if problems:
                self.say(problems[0], bad=True)
            elif missing:
                self.say(f"접속점 {missing[0]} 을 고르세요.", bad=True)
            elif cut:
                self.say(f"{cut[0]} 역이 접속점에서 잘립니다. 접속점을 옮겨 보세요.", bad=True)
            elif self.project.links:
                total = sum(abs(a - b) for a, b in map(self.project.span, range(len(self.project.legs))))
                self.say(f"모두 이어졌습니다. 약 {total / 1000:.1f} km")
            else:
                self.say("노선을 달리는 순서대로 둘 이상 넣으세요.")

    def say(self, text, bad=False):
        self.status.config(text=text, foreground="#c00000" if bad else "black")

    def link_index(self):
        return max(self.link_box.current(), 0)

    def _link(self):
        index = self.link_index()
        return self.project.links[index] if index < len(self.project.links) else None

    def _link_changed(self, look=False):
        link = self._link()
        self.choice_list.delete(*self.choice_list.get_children())
        self.pair_box.set("")
        self.pair_box.config(values=())
        for entry in (self.typed_a, self.typed_b):
            entry.delete(0, "end")
        if link is None:
            return
        for k, joint in enumerate(link.choices or ()):
            note = ("지나온 쪽" if not self.project.in_order(self.link_index(), joint) else
                    self._near(joint) if joint.score >= SURE else "불확실")
            tags = () if joint.score >= SURE and note != "지나온 쪽" else ("weak",)
            self.choice_list.insert("", "end", str(k), text=f"{joint.a:g}", tags=tags, values=(
                f"{joint.b:g}" + (" (반대)" if joint.opposite else ""), f"{joint.matched} / {joint.total}", note))
            if joint is link.picked:
                self.choice_list.selection_set(str(k))
        if link.joint:
            self.pairs = sorted(link.joint.rails)
            self.pair_box.config(values=[f"앞 노선 {a}번 → 뒤 노선 {b}번" for a, b in self.pairs])
            self.pair_box.current(self.pairs.index(link.pair))
            self.typed_a.insert(0, f"{link.joint.a:g}")
            self.typed_b.insert(0, f"{link.joint.b:g}")
            self.typed_opposite.set(link.joint.opposite)
        if look:
            self.map.look_at_joint(self.link_index())

    def _near(self, joint):
        stations = self.project.legs[self.link_index()].sketch.stations
        if not stations:
            return ""
        station = min(stations, key=lambda s: min(abs(s.start - joint.a), abs(s.stop - joint.a)))
        distance = min(abs(station.start - joint.a), abs(station.stop - joint.a))
        return station.name if distance < 1500 else f"{station.name} {distance / 1000:.0f}km"

    def _show_ends(self):
        legs = self.project.legs
        for k, entry in enumerate(self.end_boxes):
            entry.set("")
            entry.config(values=())
            if legs:
                leg = legs[-k]
                entry.config(values=["노선 끝에서"] + [f"{s.name} ({s.stop if k else s.start:g})" for s in leg.sketch.stations])
                value = leg.end if k else leg.start
                entry.set("노선 끝에서" if value is None else f"{value:g}")

    def _show_stations(self):
        selected = self.station_list.focus()
        self.station_list.delete(*self.station_list.get_children())
        for index, leg in enumerate(self.project.legs):
            for station in self.project.stations(index):
                edit = leg.edits.get(station.name)
                calls = station.calls if edit is None or edit.calls is None else edit.calls
                name = station.name if edit is None or not edit.new_name else f"{edit.new_name} ({station.name})"
                stop = station.stop if edit is None or edit.stop is None else edit.stop
                key = f"{index}/{station.name}"
                if not self.station_list.exists(key):
                    self.station_list.insert("", "end", key, text=leg.sketch.title, tags=() if calls else ("pass",),
                                             values=(name, "정차" if calls else "통과", f"{stop:g}"))
        if selected and self.station_list.exists(selected):
            self.station_list.selection_set(selected)
            self.station_list.focus(selected)

    # ---- 노선 ----
    def add_routes(self):
        names = filedialog.askopenfilenames(parent=self, title="달리는 순서대로 노선 선택", initialdir=self.folder,
                                            filetypes=[("CSV 루트", "*.csv"), ("All files", "*.*")])
        if names:
            self.folder = os.path.dirname(names[0])
            self.add_files(list(names))

    def add_files(self, names):
        def work(report):
            for k, name in enumerate(names):
                self._sketch(name, lambda p, k=k: report((k + p / 100.0) / len(names) * 100, f"읽는 중: {name}"))
            return [self._sketch(name) for name in names]

        def done(sketches):
            self._try(lambda: [self.project.add(sketch) for sketch in sketches])
            self.refresh(fit=True)
            self._search_missing()

        self._start("노선을 읽는 중...", work, done)

    def _sketch(self, name, report=None):
        key = os.path.abspath(name)
        if key not in self.sketches:
            self.sketches[key] = Sketch(key, self.encoding, report)
        return self.sketches[key]

    def _search_missing(self):
        """아직 찾지 않은 접속점의 후보를 찾고, 정하지 않은 곳은 가장 그럴듯한 것으로 정한다."""
        wanted = [i for i, link in enumerate(self.project.links) if link.choices is None]
        if not wanted:
            return

        def work(report):
            for k, index in enumerate(wanted):
                report(k / len(wanted) * 100, f"접속점 {index + 1} 을 찾는 중...")
                self.project.search(index)

        def done(_):
            look, doubtful = None, []
            for index in wanted:
                link = self.project.links[index]
                if link.joint is None:
                    if self.project.pick_best(index):
                        look = index if look is None else look
                    else:
                        doubtful.append(index + 1)
            self.refresh(fit=True, look=look)
            if doubtful:
                messagebox.showinfo("접속점", f"접속점 {doubtful[0]} 은 확실한 후보를 찾지 못했습니다.\n목록에서 고르거나 "
                                    "만나는 측점을 직접 적어 주세요.", parent=self)

        self._start("접속점을 찾는 중...", work, done)

    def _selected_route(self):
        selected = self.route_list.selection()
        return int(selected[0]) if selected else None

    def remove_route(self):
        index = self._selected_route()
        if index is not None:
            self.project.remove(index)
            self.refresh(fit=True)
            self._search_missing()

    def move_route(self, step):
        index = self._selected_route()
        if index is None or not 0 <= index + step < len(self.project.legs):
            return
        self.project.swap(min(index, index + step))
        self.route_list.focus(str(index + step))
        self.refresh(fit=True)
        self._search_missing()

    def turn_one(self):
        index = self._selected_route()
        if index is None:
            self.say("뒤집을 노선을 목록에서 고르세요.", bad=True)
            return
        self.project.turn_one(index)
        missing = [k for k in (index - 1, index) if 0 <= k < len(self.project.links) and self.project.links[k].joint is None]
        self.refresh(fit=True, look=missing[0] if missing else None)
        if missing:
            messagebox.showinfo("방향 뒤집기", f"이 방향으로 이어지는 확실한 자리를 접속점 {missing[0] + 1} 에서 찾지 못했습니다.\n"
                                "목록에서 고르거나 만나는 측점을 직접 적어 주세요.\n되돌리려면 한 번 더 뒤집으세요.", parent=self)

    def turn(self):
        if self.project.legs:
            self.project.turn()
            self.refresh(fit=True)

    # ---- 접속점 ----
    def _choice_selected(self, _event):
        selected, link = self.choice_list.selection(), self._link()
        if self.busy or not selected or link is None:
            return
        joint = link.choices[int(selected[0])]
        if joint is link.picked:
            return
        self.project.pick(self.link_index(), joint)
        self.refresh(look=self.link_index())

    def _pair_selected(self, _event):
        link = self._link()
        if link and link.joint:
            link.pair = self.pairs[self.pair_box.current()]
            self.refresh()

    def _shift(self, distance):
        link = self._link()
        if link and link.joint:
            self._try(lambda: self.project.shift(self.link_index(), distance))
            self.refresh(look=self.link_index())

    def _typed(self):
        if self._link() is None:
            return
        try:
            a, b = float(self.typed_a.get()), float(self.typed_b.get())
        except ValueError:
            messagebox.showerror("접속점", "앞 노선과 뒤 노선의 측점을 숫자로 적으세요.", parent=self)
            return
        index = self.link_index()
        if self._try(lambda: self.project.choose(index, self.project.at(index, a, b, self.typed_opposite.get()))):
            self.refresh(look=index)

    def _try(self, action):
        try:
            action()
            return True
        except ValueError as error:
            messagebox.showerror("루트 결합", str(error), parent=self)
            return False

    # ---- 출발과 도착 ----
    def _ends_changed(self):
        legs = self.project.legs
        if not legs or self.busy:
            return
        for k, entry in enumerate(self.end_boxes):
            leg, text = legs[-k], entry.get().strip()
            old = leg.end if k else leg.start
            if text in ("", "노선 끝에서"):
                value = None
            else:
                number = text[text.rfind("(") + 1:].rstrip(")") if "(" in text else text
                try:
                    value = float(number)
                except ValueError:
                    value = float("nan")
                if not leg.sketch.low <= value <= leg.sketch.high:
                    self.say(f"{'도착' if k else '출발'} 측점은 {leg.sketch.low:g}~{leg.sketch.high:g} 사이여야 합니다.", bad=True)
                    return
            if value != old:
                if k:
                    leg.end = value
                else:
                    leg.start = value
                self.refresh(fit=True)
                return

    # ---- 주행 선로 ----
    def _pick(self, index, position, rail, event):
        """지도에서 선로를 눌렀을 때"""
        if self.busy:
            return
        self.pick_menu(index, position, rail).tk_popup(event.x_root, event.y_root)

    def pick_menu(self, index, position, rail):
        leg = self.project.legs[index]
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(label=f"{leg.sketch.title}  측점 {position:g}  {rail}번 레일", state="disabled")
        menu.add_separator()

        def go():
            before = dict(leg.points)
            leg.points[position] = rail
            leg.raw_path = None
            try:
                self.project.path(index)
            except ValueError as error:
                leg.points = before
                messagebox.showerror("주행 선로", str(error), parent=self)
            self.refresh()

        def clear(positions):
            for p in positions:
                del leg.points[p]
            self.refresh()

        menu.add_command(label="여기서 이 선로로 지나기", command=go)
        near = [p for p in leg.points if abs(p - position) <= 100.0]
        if near:
            menu.add_command(label="이 부근의 지정 빼기", command=lambda: clear(near))
        if leg.points:
            menu.add_command(label="이 노선의 지정 모두 빼기", command=lambda: clear(list(leg.points)))
        return menu

    # ---- 역 ----
    def _station(self):
        """(노선, 역, 고친 내용)"""
        selected = self.station_list.selection()
        if not selected:
            return None
        index, name = selected[0].split("/", 1)
        leg = self.project.legs[int(index)]
        station = next(s for s in leg.sketch.stations if s.name == name)
        return leg, station, leg.edits.get(name) or StationEdit(0, name)

    def _keep(self, leg, station, edit):
        if edit.calls == station.calls:
            edit.calls = None
        if edit.new_name or edit.stop is not None or edit.calls is not None:
            leg.edits[station.name] = edit
        else:
            leg.edits.pop(station.name, None)
        self.refresh()

    def _toggle_station(self):
        found = self._station()
        if found:
            leg, station, edit = found
            edit.calls = not (station.calls if edit.calls is None else edit.calls)
            self._keep(leg, station, edit)

    def _rename_station(self):
        found = self._station()
        if found:
            leg, station, edit = found
            name = simpledialog.askstring("역 이름", "새 이름", initialvalue=edit.new_name or station.name, parent=self)
            if name is not None:
                name = " ".join(name.replace(",", " ").replace(";", " ").split())
                edit.new_name = "" if name == station.name else name
                self._keep(leg, station, edit)

    def _move_stop(self):
        found = self._station()
        if found:
            leg, station, edit = found
            stop = simpledialog.askfloat("정차 측점", f"{leg.sketch.title} 의 측점", parent=self,
                                         initialvalue=station.stop if edit.stop is None else edit.stop)
            if stop is not None:
                edit.stop = None if stop == station.stop else stop
                self._keep(leg, station, edit)

    def _restore_station(self):
        found = self._station()
        if found:
            found[0].edits.pop(found[1].name, None)
            self.refresh()

    # ---- 파일과 결합 ----
    def open_file(self):
        name = filedialog.askopenfilename(parent=self, title="결합 파일 열기", initialdir=self.folder,
                                          filetypes=[("텍스트", "*.txt"), ("All files", "*.*")])
        if name:
            self.folder = os.path.dirname(name)
            self.load_file(name)

    def load_file(self, name):
        def work(report):
            pieces = read_join_file(name)
            for k, piece in enumerate(pieces):
                self._sketch(piece.file, lambda p, k=k: report((k + p / 100.0) / len(pieces) * 100,
                                                               f"읽는 중: {piece.file}"))
            return JoinProject.load(pieces, self._sketch)

        def done(project):
            self.project = project
            self.refresh(fit=True)
            self._search_missing()

        self._start("결합 파일을 여는 중...", work, done)

    def save_file(self):
        try:
            pieces = self.project.pieces()
        except ValueError as error:
            messagebox.showerror("루트 결합", str(error), parent=self)
            return
        name = filedialog.asksaveasfilename(parent=self, title="결합 파일 저장 (Route 폴더 안에 두세요)", initialdir=self.folder,
                                            defaultextension=".txt", filetypes=[("텍스트", "*.txt")])
        if name:
            self._try_write(pieces, name)

    def _try_write(self, pieces, name):
        try:
            write_join_file(pieces, name)
            self.say(f"저장했습니다: {name}")
        except OSError as error:
            messagebox.showerror("루트 결합", str(error), parent=self)

    def run_join(self):
        try:
            pieces = self.project.pieces()
        except ValueError as error:
            messagebox.showerror("루트 결합", str(error), parent=self)
            return
        folder = filedialog.askdirectory(parent=self, title="route_joined.csv 를 저장할 폴더", initialdir=self.folder)
        if folder:
            self.join_to(pieces, folder)

    def join_to(self, pieces, folder):
        def work(report):
            success, error, warnings = join_routes(pieces, folder, encoding=self.encoding,
                                                   progress_callback=lambda p: report(p, "결합하는 중..."))
            if not success:
                raise ValueError(error)
            return warnings

        def done(warnings):
            self.refresh()
            text = f"결합했습니다.\n{os.path.join(folder, 'route_joined.csv')}"
            self.say(text.replace("\n", " "))
            messagebox.showinfo("루트 결합", text + "".join(f"\n\n경고: {w}" for w in warnings[:10]), parent=self)

        self._start("결합하는 중...", work, done)

    # ---- 작업 스레드 ----
    def _start(self, text, work, done):
        """work(report) 를 작업 스레드에서 하고 그 결과를 Tk 스레드의 done 에 넘긴다."""
        if self.busy:
            return
        self.busy = True
        self.say(text)
        for control in self._controls:
            control.config(state="disabled")

        def run():
            try:
                self._events.put(("done", work(lambda p, t: self._events.put(("progress", (p, t))))))
            except Exception as error:
                logger.exception("루트 결합 창 작업 오류")
                self._events.put(("error", str(error) or type(error).__name__))

        worker = threading.Thread(target=run, name="BVE-join-worker", daemon=False)
        worker.start()
        self.after(50, lambda: self._poll(worker, done))

    def _poll(self, worker, done):
        outcome = None
        while not self._events.empty():
            kind, value = self._events.get()
            if kind == "progress":
                self.progress["value"] = value[0]
                self.say(value[1])
            else:
                outcome = kind, value
        if outcome is None:
            self.after(50, lambda: self._poll(worker, done))
            return
        worker.join()
        self.busy = False
        self.progress["value"] = 0
        for control in self._controls:
            control.config(state="normal")
        if outcome[0] == "error":
            self.refresh()
            self.say(outcome[1].split("\n")[0], bad=True)
            messagebox.showerror("루트 결합", outcome[1], parent=self)
        else:
            done(outcome[1])

    def close(self):
        """닫았으면 True"""
        if self.busy:
            messagebox.showinfo("작업 진행 중", "작업이 끝난 뒤 닫아 주세요.", parent=self)
            return False
        self.destroy()
        return True
