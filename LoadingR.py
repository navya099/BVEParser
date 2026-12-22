"""Tkinter adapter: workers never access Tk widgets or dialogs."""
import logging
import queue
import threading
from tkinter import filedialog, messagebox
from RouteLoader import RouteLoader, join_routes

logger = logging.getLogger(__name__)


def askfile(parent=None):
    return filedialog.askopenfilename(parent=parent, title="루트 파일 선택", filetypes=[
        ("BVE route files", "*.csv *.rw"), ("CSV files", "*.csv"),
        ("RW files", "*.rw"), ("All files", "*.*")])


def askjoinfile(parent=None):
    return filedialog.askopenfilename(parent=parent, title="결합 파일 선택", filetypes=[
        ("텍스트", "*.txt"), ("All files", "*.*")])


def askdirectory(parent=None):
    return filedialog.askdirectory(parent=parent, title="저장 경로 선택")


class Loading:
    def __init__(self, progress_bar, status_label, button_to_disable, *, dxf_detail=False, encoding=None,
                 reverse=False, preview_only=False, reverse_path=None,
                 forward_path=None, join=False):
        """join: 루트 대신 결합 파일을 골라 여러 루트를 잇는다"""
        self.join = join
        self.forward_path = forward_path
        self.dxf_detail = dxf_detail
        self.encoding = encoding
        self.reverse = reverse
        self.reverse_path = reverse_path
        self.preview_only = preview_only
        self.progress = progress_bar
        self.status = status_label
        self.button = button_to_disable
        self.root = progress_bar.winfo_toplevel()
        self.busy = False
        self._events = queue.Queue()
        self._destination = queue.Queue(maxsize=1)
        self._worker = None

    def run(self):
        if self.busy:
            return
        self.busy = True
        self.button.config(state="disabled")
        self.progress["value"] = 0
        self.status.config(text="루트 파일 선택 중...")
        try:
            path = askjoinfile(self.root) if self.join else askfile(self.root)
            if not path:
                self._finish("cancel", "파일 선택 취소")
                return
            self.status.config(text="루트 로딩 중...")
            self._worker = threading.Thread(target=self._join_task if self.join else self._background_task, args=(path,),
                                            name="BVE-GUI-worker", daemon=False)
            self._worker.start()
        except Exception as ex:
            self._finish("error", str(ex))
            return
        self.root.after(50, self._poll)

    def _join_task(self, path):
        outcome = ("error", "알 수 없는 오류")
        try:
            self._events.put(("choose_output", None))
            output_dir, dialog_error = self._destination.get()
            if dialog_error or not output_dir:
                outcome = ("error", dialog_error) if dialog_error else ("cancel", "저장 취소")
                return
            success, error, warnings = join_routes(path, output_dir, encoding=self.encoding,
                                                   progress_callback=lambda p: self._events.put(("progress", p)))
            text = "루트 결합 성공! (route_joined.csv)" + "".join(f"\n\n경고: {w}" for w in warnings[:10])
            outcome = ("success", text) if success else ("error", f"루트 결합 실패: {error}")
        except Exception as ex:
            logger.exception("GUI 작업 오류")
            outcome = ("error", str(ex) or type(ex).__name__)
        finally:
            self._events.put(("done", outcome))

    def _background_task(self, path):
        loader = None
        outcome = ("error", "알 수 없는 오류")
        try:
            options = {key: value for key, value in (
                ("encoding", self.encoding), ("reverse", self.reverse),
                ("reverse_path", self.reverse_path if self.reverse else None),
                ("forward_path", self.forward_path),
                ("preview_only", self.preview_only)) if value}
            loader = RouteLoader(path, **options)
            success, error = loader.load(lambda p: self._events.put(("progress", p)))
            if not success:
                outcome = ("error", f"루트 로딩 실패: {error}")
                return
            # The GUI thread opens the dialog and returns the answer via a queue.
            self._events.put(("choose_output", None))
            output_dir, dialog_error = self._destination.get()
            if dialog_error:
                outcome = ("error", dialog_error)
                return
            if not output_dir:
                outcome = ("cancel", "루트 로딩 완료 / 저장 취소")
                return
            success, error = (loader.export(output_dir, dxf_detail=True)
                              if self.dxf_detail else loader.export(output_dir))
            text = "루트 로딩 및 추출 성공!"
            missing = getattr(loader, "warnings", [])
            if missing:
                text += f"\n\n경고: $Include 파일 {len(missing)}개를 찾지 못해 해당 내용이 빠졌습니다.\n"
                text += "\n".join(missing[:10])
                if len(missing) > 10:
                    text += f"\n외 {len(missing) - 10}개"
            for warning in [*getattr(loader, "forward_warnings", []), *getattr(loader, "reverse_warnings", [])]:
                text += f"\n\n경고: {warning}"
            outcome = ("success", text) if success else (
                "error", f"데이터 추출 실패: {error}")
        except Exception as ex:
            logger.exception("GUI 작업 오류")
            outcome = ("error", str(ex) or type(ex).__name__)
        finally:
            try:
                if loader is not None:
                    loader.close()
            finally:
                self._events.put(("done", outcome))

    def _poll(self):
        # Runs exclusively on Tk's main thread.
        while True:
            try:
                kind, value = self._events.get_nowait()
            except queue.Empty:
                break
            if kind == "progress":
                self.progress["value"] = value
                self.status.config(text=f"루트 로딩 진행률: {value}%")
            elif kind == "choose_output":
                try:
                    self.status.config(text="저장 폴더 선택" if self.join else "루트 로딩 완료 / 저장 폴더 선택")
                    output_dir = askdirectory(self.root)
                    if output_dir:
                        self.status.config(text="데이터 추출 중...")
                    self._destination.put((output_dir, None))
                except Exception as ex:
                    self._destination.put((None, str(ex) or type(ex).__name__))
            elif kind == "done":
                # Wait for actual thread exit before allowing a new task.
                self._complete_when_stopped(value)
                return
        self.root.after(50, self._poll)

    def _complete_when_stopped(self, outcome):
        if self._worker is not None and self._worker.is_alive():
            self.root.after(20, lambda: self._complete_when_stopped(outcome))
            return
        self._finish(*outcome)

    def _finish(self, kind, text):
        self.status.config(text=text)
        try:
            if kind == "success":
                self.progress["value"] = 100
                messagebox.showinfo("정보", text, parent=self.root)
            elif kind == "error":
                messagebox.showerror("오류", text, parent=self.root)
        finally:
            self.busy = False
            self.button.config(state="normal")
