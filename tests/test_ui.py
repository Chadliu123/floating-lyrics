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
