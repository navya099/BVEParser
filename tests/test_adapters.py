"""Isolated adapter tests: fake parser/exporter and headless fake Tk widgets.
Run in a separate process: python test_adapters.py
Does not exercise the real BVE parser, exporter, or native Tk event loop.
"""
import contextlib
import io
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class FakePlugin:
    mode = 'ok'
    instances = []
    def __init__(self):
        self.CurrentProgress = 0
        self.unloads = 0
        self.instances.append(self)
    def load(self, *args):
        if self.mode == 'init_error':
            raise RuntimeError('init error')
    def CanLoadRoute(self, path):
        return self.mode != 'invalid'
    def LoadRoute(self, path, encoding, train, obj, sound, preview, route):
        self.object_path = obj
        self.CurrentProgress = 0.5
        if self.mode == 'raise':
            raise RuntimeError('parser error')
        if self.mode == 'false':
            return False
        if self.mode != 'missing_data':
            route.route_data = {}  # Empty but valid: must not reject via truthiness.
        self.CurrentProgress = 1
        time.sleep(.12)
        return True
    def Unload(self):
        self.unloads += 1


class FakeExporter:
    mode = 'ok'
    def __init__(self, output_dir):
        self.output_dir = Path(output_dir)
    def extract_and_save(self, data, route):
        if self.mode == 'raise':
            raise RuntimeError('export error')
        if self.mode == 'false':
            return False
        (self.output_dir / 'exported.txt').write_text('mock output')
        return True


def fake_module(name, **attrs):
    module = types.ModuleType(name)
    module.__dict__.update(attrs)
    sys.modules[name] = module


fake_module('RouteViewer.System.Host', Host=object)
fake_module('OpenBveApi.System.BaseOptions', BaseOptions=object)
fake_module('Plugins.RouteCsvRw.Plugin', Plugin=FakePlugin)
fake_module('RouteManager2.CurrentRoute', CurrentRoute=type('CurrentRoute', (), {}))
fake_module('OpenBveApi.System.TextEncoding', TextEncoding=type('Encoding', (), {
    'get_system_encoding_from_file': staticmethod(lambda path: 'utf-8')}))
fake_module('expor_module.exporter', BVEExporter=FakeExporter)

from RouteLoader import RouteLoader
import main_cui
import LoadingR


class FakeRoot:
    def __init__(self):
        self.tasks = []
        self.owner = threading.get_ident()
    def check(self):
        assert threading.get_ident() == self.owner, 'Tk access outside main thread'
    def after(self, delay, callback):
        self.check()
        self.tasks.append(callback)
    def drain(self, loading):
        deadline = time.monotonic() + 3
        while loading.busy:
            if time.monotonic() > deadline:
                raise AssertionError('GUI did not finish')
            if self.tasks:
                self.tasks.pop(0)()
            time.sleep(.005)


class FakeWidget:
    def __init__(self, root):
        self.root = root
        self.values = {}
    def winfo_toplevel(self):
        self.root.check()
        return self.root
    def config(self, **kwargs):
        self.root.check()
        self.values.update(kwargs)
    def __setitem__(self, key, value):
        self.root.check()
        self.values[key] = value


class AdapterTests(unittest.TestCase):
    def setUp(self):
        FakePlugin.mode = FakeExporter.mode = 'ok'
        FakePlugin.instances.clear()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.railway = self.base / 'Railway'
        (self.railway / 'Object').mkdir(parents=True)
        (self.railway / 'Route' / '노선').mkdir(parents=True)
        self.route = self.railway / 'Route' / '노선' / 'test.csv'
        self.route.touch()
        self.output = self.base / '결과'

    def assert_no_monitor(self):
        self.assertFalse(any(t.name == 'BVE-progress' for t in threading.enumerate()))

    def test_load_export_and_cleanup(self):
        loader = RouteLoader(self.route)
        progress = []
        self.assertEqual(loader.load(progress.append), (True, None))
        self.assertEqual(progress[0], 0)
        self.assertEqual(progress[-1], 100)
        self.assertEqual(progress, sorted(set(progress)))
        self.assertEqual(loader.plugin.object_path, str(self.railway / 'Object'))
        self.assertEqual(loader.export(self.output), (True, None))
        self.assertTrue((self.output / 'exported.txt').is_file())
        loader.close(); loader.close()
        self.assertEqual(loader.plugin.unloads, 1)
        self.assert_no_monitor()

    def test_failures_stop_monitor(self):
        for mode in ('invalid', 'false', 'raise', 'init_error'):
            with self.subTest(mode=mode):
                FakePlugin.mode = mode
                loader = RouteLoader(self.route)
                progress = []
                self.assertFalse(loader.load(progress.append)[0])
                self.assertNotIn(100, progress)
                loader.close()
                self.assertEqual(loader.plugin.unloads, 1)
                self.assert_no_monitor()

    def test_missing_file(self):
        loader = RouteLoader(self.base / 'missing.csv')
        self.assertFalse(loader.load()[0])
        self.assertEqual(loader.plugin.unloads, 0)

    def test_missing_data(self):
        FakePlugin.mode = 'missing_data'
        loader = RouteLoader(self.route)
        try:
            self.assertTrue(loader.load()[0])
            self.assertFalse(loader.export(self.output)[0])
        finally:
            loader.close()

    def test_cui_modes(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main_cui.main([str(self.route), '--load-only']), 0)
            self.assertEqual(main_cui.main([str(self.route), '-o', str(self.output)]), 0)
            with patch('builtins.input', side_effect=[f'"{self.route}"', '']):
                self.assertEqual(main_cui.main([]), 2)
            FakeExporter.mode = 'false'
            self.assertEqual(main_cui.main([str(self.route), '-o', str(self.output)]), 1)
            FakePlugin.mode = 'false'
            self.assertEqual(main_cui.main([str(self.route), '--load-only']), 1)
        self.assertTrue(all(p.unloads == 1 for p in FakePlugin.instances))
        self.assert_no_monitor()

    def gui(self, file, output, expected, dialog_error=False):
        root = FakeRoot()
        progress, status, button = (FakeWidget(root) for _ in range(3))
        loading = LoadingR.Loading(progress, status, button)
        messages = []
        def askfile(parent):
            root.check(); return file
        def askdirectory(parent):
            root.check()
            if dialog_error:
                raise RuntimeError('dialog error')
            return output
        def message(title, value, **kwargs):
            root.check(); messages.append((title, value))
        with patch.object(LoadingR, 'askfile', askfile), patch.object(LoadingR, 'askdirectory', askdirectory), \
             patch.object(LoadingR.messagebox, 'showinfo', message), patch.object(LoadingR.messagebox, 'showerror', message):
            loading.run(); root.drain(loading)
        self.assertEqual(button.values['state'], 'normal')
        self.assertIn(expected, status.values['text'])
        self.assertFalse(loading.busy)
        self.assert_no_monitor()
        return messages

    def test_gui_success_repeat(self):
        for _ in range(2):
            self.gui(str(self.route), str(self.output), '추출 성공')
        self.assertEqual([p.unloads for p in FakePlugin.instances], [1, 1])

    def test_gui_cancel(self):
        self.assertEqual(self.gui('', '', '파일 선택 취소'), [])
        self.assertEqual(self.gui(str(self.route), '', '저장 취소'), [])
        self.assertEqual(FakePlugin.instances[-1].unloads, 1)

    def test_gui_errors(self):
        FakePlugin.mode = 'raise'
        self.gui(str(self.route), str(self.output), '루트 로딩 실패')
        FakePlugin.mode = 'ok'
        FakeExporter.mode = 'raise'
        self.gui(str(self.route), str(self.output), '데이터 추출 실패')
        self.gui(str(self.route), str(self.output), 'dialog error', dialog_error=True)
        self.assertTrue(all(p.unloads == 1 for p in FakePlugin.instances))


if __name__ == '__main__':
    unittest.main(verbosity=2)
