"""介面測試（Qt offscreen 模式，不需要螢幕）"""
import logging
import threading

import pytest

from media_info import NowPlaying


class FakeWatcher:
    def __init__(self, np=None):
        self.np = np

    def get(self):
        return self.np


@pytest.fixture
def win(qapp):
    import main
    w = main.LyricsWindow(dict(main.DEFAULT_CONFIG), FakeWatcher(NowPlaying("app", "Song", "Art", "", 200, 5, True)))
    w.loader.request = lambda np: None                    # 不要真的去查歌詞
    yield w
    w.tray.hide()
    w.close()


def test_paint_with_lyrics(win):
    from lyrics import lyrics_from_lrc
    win.lyrics = lyrics_from_lrc("[00:01.00]第一句\n[00:08.00]第二句")
    win.track_key = win.watcher.np.key
    win.tick()
    assert win.cur_text == "第一句" and win.next_text == "第二句"
    win.paintEvent(None)


def test_song_offset_applies(win):
    from lyrics import lyrics_from_lrc
    win.lyrics = lyrics_from_lrc("[00:01.00]第一句\n[00:08.00]第二句")
    win.track_key = win.watcher.np.key
    win.change_offset(+0.5)
    win.change_offset(+2.5)                       # 5 + 3 = 8 秒 → 第二句
    win.tick()
    assert win.cur_text == "第二句"
    win.watcher.np = NowPlaying("app", "Other", "Art", "", 100, 5, True)
    assert win.song_offset() == 0.0               # 別首歌不受影響


def test_menu_is_compact(win):
    texts = [a.text() for a in win.build_menu().actions() if a.text()]
    assert "設定…" in texts and "結束" in texts and len(texts) <= 12
    win.watcher.np = None
    acts = {a.text(): a for a in win.build_menu().actions()}
    assert not acts["選擇歌詞版本…（手動修正）"].isEnabled()


def test_settings_dialog_applies_live(win):
    import main
    win.open_settings()
    d = win._settings
    d.font_size.setValue(40)
    d.bg.setCurrentIndex(3)
    d.song_info.setCurrentIndex(2)
    d.global_offset.setValue(-1.5)
    d.song_offset.setValue(2.0)
    d.text_color._pick("#FFD6E6")
    d.karaoke.setChecked(False)
    c = main.load_config()
    assert (c["font_size"], c["bg_level"], c["song_info"], c["offset"], c["text_color"], c["karaoke"]) == \
        (40, 3, 2, -1.5, "#FFD6E6", False)
    assert win.song_offset() == 2.0
    win.change_offset(None)
    assert d.song_offset.value() == 0.0           # 右鍵改的會同步到設定視窗
    d.reset_look()
    assert win.cfg["font_size"] == main.DEFAULT_CONFIG["font_size"]
    d.close()


def test_picker_dialog(qapp, tmp_path, monkeypatch):
    from lyrics import LyricsProvider
    from lyrics_picker import LyricsPicker
    p = LyricsProvider(str(tmp_path / "c.json"))
    res = [{"id": 1, "trackName": "Song", "artistName": "Art", "albumName": "A", "duration": 200,
            "syncedLyrics": "[00:10.70]a", "plainLyrics": "a"},
           {"id": 2, "trackName": "Song", "artistName": "Art", "albumName": "B", "duration": 200,
            "syncedLyrics": "[00:01.20]a", "plainLyrics": "a"}]
    monkeypatch.setattr(p, "search", lambda *a, **k: res)
    msgs = []
    dlg = LyricsPicker(p, NowPlaying("app", "Song", "Art", "", 200, 0, True), msgs.append)
    dlg._on_results(dlg._seq, res, "")
    assert dlg.table.rowCount() == 2 and dlg.table.item(0, 4).text() == "10.7 秒"
    assert "第一句的時間不同" in dlg.status.text()
    # 長度、第一句、歌詞欄要完整放得下文字（Windows 11 外觀邊距較大，曾被截成「…」）
    fm = dlg.table.fontMetrics()
    for c in dlg.FIT_COLS:
        for r in range(dlg.table.rowCount()):
            need = fm.horizontalAdvance(dlg.table.item(r, c).text()) + dlg.CELL_PAD
            assert dlg.table.columnWidth(c) >= need, (c, dlg.table.item(r, c).text())
    dlg.table.selectRow(0)
    dlg.apply()
    assert p.get("Song", "Art", "", 200).source == "manual" and msgs


def test_applog_captures_print_and_thread_errors(tmp_path):
    import sys

    import applog
    old = sys.stdout, sys.stderr, sys.excepthook, threading.excepthook
    try:
        path = applog.setup(str(tmp_path / "t.log"))
        print("[歌詞] 測試輸出")
        t = threading.Thread(target=lambda: 1 / 0)
        t.start()
        t.join()
        for h in applog.log.handlers:
            h.flush()
        text = open(path, encoding="utf-8").read()
        assert "[歌詞] 測試輸出" in text and "ZeroDivisionError" in text
    finally:
        sys.stdout, sys.stderr, sys.excepthook, threading.excepthook = old
        for h in list(applog.log.handlers):
            h.close()
            applog.log.removeHandler(h)
        logging.shutdown


def test_romaji_pure_functions():
    import romaji
    assert romaji.is_japanese(["君の名は", "夢ならば", "どれほど"])
    assert not romaji.is_japanese(["告白氣球", "塞納河畔"])
    assert romaji.is_romaji("kimi no na wa") and not romaji.is_romaji("Hello world")


# ---------------------------------------------------------------- 自動檢查更新
INFO = {"version": "9.9.9", "url": "u", "size": 1, "sha256": "0" * 64, "commit": "", "date": "2026-12-22",
        "page": "p"}


def _sync_check(monkeypatch, result, err=""):
    """把背景執行緒換成同步呼叫，測試比較好寫"""
    import updater
    calls = []

    def fake_run(self, signal):
        calls.append(1)
        signal.emit(result, err)
    import main
    monkeypatch.setattr(main.UpdateController, "_run_check", fake_run)
    monkeypatch.setattr(updater, "frozen", lambda: True)
    import build_info
    monkeypatch.setattr(build_info, "VERSION", "1.1.20")     # 打包版一定有版本號（不是 dev）
    return calls


def test_auto_update_due_logic(win):
    c = win.updates
    win.cfg["last_update_check"] = 1000.0
    assert not c.auto_due(now=1000.0 + 3600)
    assert c.auto_due(now=1000.0 + 24 * 3600)
    win.cfg["auto_update"] = False
    assert not c.auto_due(now=10 ** 10)


def test_auto_update_notifies_once_and_click_offers(win, monkeypatch):
    calls = _sync_check(monkeypatch, INFO)
    shown, offered = [], []
    monkeypatch.setattr(win, "notify", lambda text, ms=2500, on_click=None: shown.append((text, on_click)))
    monkeypatch.setattr(win.updates, "_on_checked", lambda info, err: offered.append(info))
    win.cfg.update(auto_update=True, last_update_check=0.0, notified_version="")
    win.updates.auto_check()
    assert calls and "9.9.9" in shown[-1][0] and win.cfg["notified_version"] == "9.9.9"
    assert "更新到 v9.9.9" in [a.text() for a in win.build_menu().actions()][-4]
    shown[-1][1]()                                   # 點通知 → 進入詢問更新
    assert offered == [INFO]
    win.updates.busy = False
    win.cfg["last_update_check"] = 0.0
    n = len(shown)
    win.updates.auto_check()                         # 同一版不再重複通知
    assert len(shown) == n
    win.updates.auto_check()                         # 未滿 24 小時：根本不檢查
    assert len(calls) == 2


def test_auto_update_silent_on_error_and_latest(win, monkeypatch):
    shown = []
    monkeypatch.setattr(win, "notify", lambda *a, **k: shown.append(a))
    win.cfg.update(auto_update=True, last_update_check=0.0)
    _sync_check(monkeypatch, None, "連不上 GitHub")
    win.updates.auto_check()
    win.cfg["last_update_check"] = 0.0
    _sync_check(monkeypatch, dict(INFO, version="0.0.1"))
    win.updates.auto_check()
    assert shown == [] and win.updates.available is None


def test_message_click_action(win):
    hits = []
    win.notify("a", on_click=lambda: hits.append(1))
    win._on_message_clicked()
    win._on_message_clicked()                        # 點過就清掉
    win.notify("b")
    win._on_message_clicked()
    assert hits == [1]


def test_sanitize_update_fields():
    import time

    import main
    c = main._sanitize({"notified_version": "../../x", "last_update_check": time.time() + 10 ** 7})
    assert c["notified_version"] == "" and c["last_update_check"] == 0.0
    c = main._sanitize({"notified_version": "1.1.30", "auto_update": False})
    assert c["notified_version"] == "1.1.30" and c["auto_update"] is False


def test_settings_shows_last_update_check(win):
    win.cfg["last_update_check"] = 0.0
    win.open_settings()
    assert "還沒有檢查過" in win._settings.last_check.text()
    win._settings.close()
    win._settings = None
    win.cfg["last_update_check"] = 1766400000.0
    win.open_settings()
    assert "上次自動檢查：20" in win._settings.last_check.text()
    win._settings.close()


def test_hard_exit_returns_code(tmp_path):
    """在獨立程序裡建立視窗後呼叫 hard_exit：結束碼要正確傳出，不能當掉"""
    import os
    import subprocess  # nosec B404 - 測試只執行本機 Python
    import sys
    code = (
        "import main\n"
        "from PySide6.QtWidgets import QApplication\n"
        "app = QApplication([])\n"
        "class W:\n"
        "    def get(self): return None\n"
        "w = main.LyricsWindow(dict(main.DEFAULT_CONFIG), W())\n"
        "main.SettingsDialog(w).close()\n"          # 關閉時自動刪除的視窗：曾造成結束時當機
        "main.hard_exit(7)\n")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    r = subprocess.run([sys.executable, "-c", code], cwd=root, env=env, timeout=60,  # nosec B603
                       capture_output=True)
    assert r.returncode == 7, r.stderr.decode(errors="replace")[-500:]
