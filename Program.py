import tkinter as tk
from tkinter import filedialog, ttk, messagebox
from loggermodule import logger
from LoadingR import Loading
from JoinWindow import JoinWindow


class Program(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("BVE Parser for Python")
        self.geometry("520x440")
        self.loading = None
        self.dxf_detail = tk.BooleanVar(self, value=False)
        ttk.Checkbutton(self, text="상세 평면 및 종단 DXF 추가 출력 (R5)",
                        variable=self.dxf_detail).pack(pady=5)
        self.reverse = tk.BooleanVar(self, value=False)
        self.reverse_button = ttk.Checkbutton(self, text="역방향 루트 생성 (route_reversed.csv)",
                                              variable=self.reverse, command=self._sync_modes)
        self.reverse_button.pack(pady=3)
        self.reverse_path = tk.StringVar(self)
        path_row = ttk.Frame(self)
        path_row.pack(pady=3)
        ttk.Label(path_row, text="역방향 주행 선로 (비우면 0번):").pack(side="left")
        self.reverse_path_entry = ttk.Entry(path_row, textvariable=self.reverse_path, width=22, state="disabled")
        self.reverse_path_entry.pack(side="left")
        ttk.Button(path_row, text="파일", width=5, command=self._choose_path_file).pack(side="left")
        self.forward_path = tk.StringVar(self)
        forward_row = ttk.Frame(self)
        forward_row.pack(pady=3)
        ttk.Label(forward_row, text="정방향 주행 선로 (비우면 만들지 않음):").pack(side="left")
        ttk.Entry(forward_row, textvariable=self.forward_path, width=22).pack(side="left")
        ttk.Button(forward_row, text="파일", width=5, command=self._choose_forward_path).pack(side="left")
        self.preview_only = tk.BooleanVar(self, value=False)
        self.preview_button = ttk.Checkbutton(self, text="미리보기 전용 (선형만)",
                                              variable=self.preview_only, command=self._sync_modes)
        self.preview_button.pack(pady=3)
        self.encoding = tk.StringVar(self, value="자동 감지")
        encoding_row = ttk.Frame(self)
        encoding_row.pack(pady=3)
        ttk.Label(encoding_row, text="루트 인코딩:").pack(side="left")
        ttk.Combobox(encoding_row, textvariable=self.encoding, state="readonly", width=18,
                     values=("자동 감지", "utf-8", "cp949", "euc_kr", "cp932", "shift_jis",
                             "utf-16", "utf-16-le", "utf-16-be", "utf-32", "cp1252", "euc_jp")).pack(side="left")
        self.new_task_button = tk.Button(self, text="파일 열기", command=self.file_open)
        self.new_task_button.pack(pady=10)
        self.join_window = None
        join_row = ttk.Frame(self)
        join_row.pack(pady=2)
        self.join_window_button = tk.Button(join_row, text="루트 결합 창", command=self.join_window_open)
        self.join_window_button.pack(side="left", padx=3)
        self.join_button = tk.Button(join_row, text="결합 파일로 바로 결합", command=self.join_open)
        self.join_button.pack(side="left", padx=3)
        self.exit_button = tk.Button(self, text="종료", command=self.close_application)
        self.exit_button.pack(pady=10)
        self.progress = ttk.Progressbar(self, orient="horizontal", length=400,
                                        mode="determinate", maximum=100)
        self.progress.pack(pady=5)
        self.status = tk.Label(self, text="대기 중...", wraplength=460)
        self.status.pack()
        self.protocol("WM_DELETE_WINDOW", self.close_application)
        logger.info('MainWindow 초기화 완료')

    def _sync_modes(self):
        # 역방향 생성에는 구조물 데이터가 필요하므로 두 모드는 함께 쓸 수 없다.
        self.preview_button.config(state="disabled" if self.reverse.get() else "normal")
        self.reverse_button.config(state="disabled" if self.preview_only.get() else "normal")

        self.reverse_path_entry.config(state="normal" if self.reverse.get() else "disabled")

    def _ask_path_file(self):
        return filedialog.askopenfilename(parent=self, title="주행 선로 파일 선택",
                                          filetypes=[("텍스트", "*.txt *.csv"), ("All files", "*.*")])

    def _choose_forward_path(self):
        name = self._ask_path_file()
        if name:
            self.forward_path.set(name)

    def _choose_path_file(self):
        name = self._ask_path_file()
        if name:
            self.reverse.set(True)
            self.reverse_path.set(name)
            self._sync_modes()

    def file_open(self):
        if self.loading is not None and self.loading.busy:
            return
        self.loading = Loading(self.progress, self.status, self.new_task_button,
                               dxf_detail=self.dxf_detail.get(),
                               reverse=self.reverse.get(), reverse_path=self.reverse_path.get().strip() or None,
                               forward_path=self.forward_path.get().strip() or None,
                               preview_only=self.preview_only.get(),
                               encoding=None if self.encoding.get() == "자동 감지" else self.encoding.get())
        self.loading.run()

    def join_open(self):
        if self.loading is not None and self.loading.busy:
            return
        self.loading = Loading(self.progress, self.status, self.new_task_button, join=True,
                               encoding=None if self.encoding.get() == "자동 감지" else self.encoding.get())
        self.loading.run()

    def join_window_open(self):
        if self.join_window is not None and self.join_window.winfo_exists():
            self.join_window.lift()
            return
        self.join_window = JoinWindow(self, None if self.encoding.get() == "자동 감지" else self.encoding.get())

    def close_application(self):
        if self.join_window is not None and self.join_window.winfo_exists() and not self.join_window.close():
            return
        if self.loading is not None and self.loading.busy:
            messagebox.showinfo("작업 진행 중", "작업이 끝난 뒤 종료해 주세요.", parent=self)
            return
        self.destroy()
