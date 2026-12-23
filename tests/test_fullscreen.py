from fullscreen import WS_CAPTION, Foreground, is_fullscreen

MON = (0, 0, 1920, 1080)


def fg(**k):
    d = dict(pid=100, cls="UnityWndClass", rect=MON, monitor=1, monitor_rect=MON)
    d.update(k)
    return Foreground(**d)


def test_fullscreen_game_on_same_monitor():
    assert is_fullscreen(fg(), own_pid=1, own_monitor=1)
    assert is_fullscreen(fg(rect=(-8, -8, 1928, 1088)), 1, 1)     # 比螢幕大一點也算


def test_not_fullscreen_cases():
    assert not is_fullscreen(None, 1, 1)
    assert not is_fullscreen(fg(pid=1), 1, 1)                      # 自己的視窗
    assert not is_fullscreen(fg(cls="WorkerW"), 1, 1)              # 桌面
    assert not is_fullscreen(fg(monitor=2), 1, 1)                  # 另一個螢幕
    assert not is_fullscreen(fg(rect=(0, 0, 1920, 1040)), 1, 1)    # 一般視窗（沒蓋到工作列）
    assert not is_fullscreen(fg(iconic=True), 1, 1)
    assert not is_fullscreen(fg(visible=False), 1, 1)
    # 工作列自動隱藏時的一般最大化視窗：有標題列 → 不算全螢幕
    assert not is_fullscreen(fg(rect=(-8, -8, 1928, 1088), zoomed=True, style=WS_CAPTION), 1, 1)


def test_unknown_own_monitor_still_works():
    assert is_fullscreen(fg(monitor=5), 1, None)


def test_window_hides_when_fullscreen(qapp, monkeypatch):
    import fullscreen
    import main
    from media_info import NowPlaying

    class W:
        def get(self):
            return NowPlaying("a", "Song", "Art", "", 200, 5, True)
    win = main.LyricsWindow(dict(main.DEFAULT_CONFIG), W())
    win.loader.request = lambda np: None
    monkeypatch.setattr(fullscreen, "monitor_of", lambda h: 1)
    monkeypatch.setattr(fullscreen, "query_foreground", lambda: fg())
    win.tick()
    assert win.target_opacity == 0.0
    win.cfg["hide_fullscreen"] = False
    win.tick()
    assert win.target_opacity == 1.0
    win.cfg["hide_fullscreen"] = True
    win._fs_at = -1.0
    monkeypatch.setattr(fullscreen, "query_foreground", lambda: fg(rect=(0, 0, 800, 600)))
    win.tick()
    assert win.target_opacity == 1.0
    win.tray.hide()
    win.close()
