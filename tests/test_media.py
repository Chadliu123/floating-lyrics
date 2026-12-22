import datetime as dt

import media_info as mi
from media_info import PositionTracker, RawSnapshot


def snap(pos, playing=True, updated=None, title="t", duration=200):
    return RawSnapshot(app_id="app", title=title, artist="a", album="", duration=duration,
                       position=pos, last_updated=updated, playing=playing)


def test_position_extrapolation_and_pause():
    now = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
    tr = PositionTracker()
    tr.update(snap(10, updated=now - dt.timedelta(seconds=2)), now_utc=now, mono=100.0)
    assert abs(tr.estimate(100.0) - 12) < 1e-6          # 加上回報後經過的 2 秒
    assert abs(tr.estimate(103.0) - 15) < 1e-6          # 播放中持續往前推
    tr.update(snap(15, playing=False, updated=now), now_utc=now, mono=103.0)
    assert tr.estimate(110.0) == 15                     # 暫停就停住
    tr.update(snap(199, updated=now), now_utc=now, mono=0.0)
    assert tr.estimate(50.0) == 200                     # 不超過歌曲長度


class _PI:
    def __init__(self, playing):
        self.playback_status = 4 if playing else 5


class _S:
    def __init__(self, aumid, playing):
        self.source_app_user_model_id, self.p = aumid, playing

    def get_playback_info(self):
        return _PI(self.p)


class _M:
    def __init__(self, sessions, current=None):
        self.s, self.c = sessions, current

    def get_sessions(self):
        return self.s

    def get_current_session(self):
        return self.c


def test_pick_session_prefers_playing(monkeypatch):
    monkeypatch.setattr(mi, "_last_aumid", "")
    ytm, sp = _S("th-ch.youtube-music", False), _S("Spotify.exe", True)

    def pick(m):
        return mi._pick_session(m).source_app_user_model_id
    assert pick(_M([ytm, sp], ytm)) == "Spotify.exe"        # 暫停的 YouTube Music 不搶
    sp.p = False
    assert pick(_M([ytm, sp], ytm)) == "Spotify.exe"        # 全部暫停：維持上一個
    ytm.p = sp.p = True
    assert pick(_M([ytm, sp], sp)) == "th-ch.youtube-music"  # 同時播放：YouTube Music 優先
    assert mi._pick_session(_M([], None)) is None
