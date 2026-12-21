"""
media_info.py — 透過 Windows SMTC 取得目前播放資訊

SMTC = System Media Transport Controls（就是 Windows 音量鍵旁邊跳出來的那個媒體控制面板）。
th-ch/youtube-music、Chrome、Edge 播放時都會把歌名、歌手、進度回報給 SMTC。

重點：SMTC 的 timeline position 不是即時更新的（有的 App 只在換歌/暫停/拖動時才更新），
所以這裡用「錨點 + 經過時間」自己推算目前秒數：
    目前秒數 = 錨點秒數 + (現在 - 錨點建立時間)      ← 播放中
    目前秒數 = 錨點秒數                             ← 暫停中（停止推算）

單獨執行本檔可測試：  python media_info.py
"""

from __future__ import annotations

import asyncio
import datetime as dt
import threading
import time
from dataclasses import dataclass

# SMTC 的播放狀態列舉值：GlobalSystemMediaTransportControlsSessionPlaybackStatus
STATUS_PLAYING = 4
STATUS_PAUSED = 5


@dataclass
class RawSnapshot:
    """從 SMTC 讀到的原始資料（尚未推算）"""
    app_id: str
    title: str
    artist: str
    album: str
    duration: float          # 歌曲長度（秒），拿不到時為 0
    position: float          # SMTC 回報的位置（秒，可能是舊的）
    last_updated: dt.datetime | None  # SMTC 回報該位置的時間（UTC）
    playing: bool


@dataclass
class NowPlaying:
    """給 UI 用的最終資料（position 已推算）"""
    app_id: str
    title: str
    artist: str
    album: str
    duration: float
    position: float
    playing: bool

    @property
    def key(self) -> str:
        """用來判斷是否換歌"""
        return f"{self.title}\x00{self.artist}"


# ---------------------------------------------------------------------------
# 型別轉換小工具：不同版本的 winrt / winsdk 對 TimeSpan、DateTime 的轉換方式不同
# ---------------------------------------------------------------------------
def _to_seconds(v) -> float:
    if v is None:
        return 0.0
    if isinstance(v, dt.timedelta):
        return v.total_seconds()
    if hasattr(v, "duration"):          # 舊版 winrt：TimeSpan 物件，單位 100ns
        return v.duration / 10_000_000
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _to_utc(v) -> dt.datetime | None:
    if isinstance(v, dt.datetime):
        if v.tzinfo is None:
            v = v.replace(tzinfo=dt.timezone.utc)
        # 有些 App 回報 1601 年之類的無效時間，視為沒有
        if v.year < 2000:
            return None
        return v
    if hasattr(v, "universal_time"):    # 舊版 winrt：100ns since 1601-01-01
        if v.universal_time <= 0:
            return None
        epoch = dt.datetime(1601, 1, 1, tzinfo=dt.timezone.utc)
        return epoch + dt.timedelta(microseconds=v.universal_time / 10)
    return None


def _import_manager():
    """優先用新版 winrt 套件，沒有的話退回 winsdk"""
    try:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as Manager,
        )
        return Manager
    except ImportError:
        from winsdk.windows.media.control import (  # type: ignore
            GlobalSystemMediaTransportControlsSessionManager as Manager,
        )
        return Manager


_last_aumid = ""     # 上一次選中的播放器，用來避免在幾個播放器之間跳來跳去


def _pick_session(manager):
    """
    多個媒體來源時怎麼選：
      1. 正在播放的優先（YouTube Music → 名稱含 music → 上次選的 → 其他）
      2. 都沒在播放：沿用上次選的播放器（暫停時歌詞停在原本那首）
      3. 否則用系統目前的 session，再不然用 YouTube / music 優先
    """
    global _last_aumid
    try:
        sessions = list(manager.get_sessions())
    except Exception:
        sessions = []

    def aumid(s) -> str:
        try:
            return (s.source_app_user_model_id or "").lower()
        except Exception:
            return ""

    def playing(s) -> bool:
        try:
            return int(s.get_playback_info().playback_status) == STATUS_PLAYING
        except Exception:
            return False

    def score(s) -> int:
        a = aumid(s)
        sc = 20 if "youtube" in a else 10 if "music" in a else 0
        if _last_aumid and a == _last_aumid:
            sc += 1                         # 同分時沿用上次的
        return sc

    active = [s for s in sessions if playing(s)]
    best = max(active, key=score, default=None)
    if best is None and _last_aumid:
        best = next((s for s in sessions if aumid(s) == _last_aumid), None)
    if best is None:
        try:
            best = manager.get_current_session()
        except Exception:
            best = None
    if best is None:
        best = max(sessions, key=score, default=None)
    if best is not None:
        _last_aumid = aumid(best)
    return best


async def read_smtc(manager) -> RawSnapshot | None:
    """讀一次 SMTC，沒有媒體 session 時回傳 None"""
    session = _pick_session(manager)
    if session is None:
        return None
    props = await session.try_get_media_properties_async()
    if props is None:          # App 還沒提供歌曲資訊（例如剛開啟）
        return None
    tl = session.get_timeline_properties()
    info = session.get_playback_info()

    start = _to_seconds(tl.start_time)
    end = _to_seconds(tl.end_time)
    return RawSnapshot(
        app_id=session.source_app_user_model_id or "",
        title=(props.title or "").strip(),
        artist=(props.artist or "").strip(),
        album=(props.album_title or "").strip(),
        duration=max(0.0, end - start),
        position=max(0.0, _to_seconds(tl.position) - start),
        last_updated=_to_utc(tl.last_updated_time),
        playing=int(info.playback_status) == STATUS_PLAYING,
    )


class PositionTracker:
    """
    把 SMTC 不定時更新的位置，推算成平滑的「目前秒數」。
    與 SMTC 無關，純邏輯，方便在任何平台測試。
    """

    def __init__(self):
        self.raw: RawSnapshot | None = None
        self._sig = None            # SMTC 上次回報的 (歌, 位置, 更新時間)
        self._anchor_pos = 0.0      # 錨點秒數
        self._anchor_mono = 0.0     # 錨點建立時的 time.monotonic()
        self._playing = False

    def estimate(self, mono: float | None = None) -> float:
        mono = time.monotonic() if mono is None else mono
        pos = self._anchor_pos
        if self._playing:
            pos += mono - self._anchor_mono
        if self.raw and self.raw.duration > 0:
            pos = min(pos, self.raw.duration)
        return max(0.0, pos)

    def update(self, raw: RawSnapshot | None,
               now_utc: dt.datetime | None = None, mono: float | None = None):
        mono = time.monotonic() if mono is None else mono
        now_utc = now_utc or dt.datetime.now(dt.timezone.utc)
        if raw is None:
            self.raw, self._sig, self._playing = None, None, False
            return

        sig = (raw.title, raw.artist, round(raw.position, 2), raw.last_updated)
        if sig != self._sig:
            # SMTC 給了新的位置 → 以它為準重新建立錨點
            pos = raw.position
            if raw.playing and raw.last_updated is not None:
                age = (now_utc - raw.last_updated).total_seconds()
                # 只信任合理範圍內的時間差（避免時鐘異常造成亂跳）
                limit = raw.duration if raw.duration > 0 else 3600
                if 0 <= age <= limit:
                    pos += age
            self._anchor_pos, self._anchor_mono = pos, mono
            self._sig = sig
        elif raw.playing != self._playing:
            # 位置沒更新、只有播放/暫停切換 → 從目前推算值接續
            self._anchor_pos = self.estimate(mono)
            self._anchor_mono = mono

        self._playing = raw.playing
        self.raw = raw

    def now_playing(self) -> NowPlaying | None:
        r = self.raw
        if r is None or not r.title:
            return None
        return NowPlaying(r.app_id, r.title, r.artist, r.album,
                          r.duration, self.estimate(), self._playing)


class MediaWatcher:
    """
    在背景執行緒輪詢 SMTC（每 0.5 秒），UI 執行緒隨時呼叫 get() 取得最新狀態。
    WinRT 的 import 與呼叫都放在背景執行緒，避免和 Qt 主執行緒的 COM 設定衝突。
    """

    def __init__(self, interval: float = 0.5):
        self.interval = interval
        self.tracker = PositionTracker()
        self.error: str | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()

    def get(self) -> NowPlaying | None:
        with self._lock:
            return self.tracker.now_playing()

    def _run(self):
        try:
            asyncio.run(self._loop())
        except Exception as e:  # 例如沒裝 winrt、或不是 Windows
            self.error = f"SMTC 無法使用：{e!r}"
            print(self.error)

    async def _loop(self):
        Manager = _import_manager()
        manager = await Manager.request_async()
        while not self._stop.is_set():
            try:
                raw = await read_smtc(manager)
                self.error = None
            except Exception as e:
                raw = None
                self.error = repr(e)
            with self._lock:
                self.tracker.update(raw)
            await asyncio.sleep(self.interval)


# ---------------------------------------------------------------------------
# 單獨執行：每秒印出目前抓到的歌曲資訊
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    async def _list_all():
        Manager = _import_manager()
        manager = await Manager.request_async()
        print("== 所有媒體 session ==")
        for s in manager.get_sessions():
            print("  -", s.source_app_user_model_id)
        cur = manager.get_current_session()
        print("系統目前 session：", cur.source_app_user_model_id if cur else None)
        print()

    asyncio.run(_list_all())
    w = MediaWatcher()
    w.start()
    print("每秒印一次，Ctrl+C 結束\n")
    try:
        while True:
            time.sleep(1)
            np = w.get()
            if w.error:
                print("錯誤：", w.error)
            if np is None:
                print("（沒有播放中的媒體）")
                continue
            m, s = divmod(np.position, 60)
            dm, ds = divmod(np.duration, 60)
            print(f"[{'▶' if np.playing else '⏸'}] {np.title} / {np.artist} / {np.album}"
                  f"  {int(m):02d}:{s:05.2f} / {int(dm):02d}:{ds:05.2f}  ({np.app_id})")
    except KeyboardInterrupt:
        w.stop()
