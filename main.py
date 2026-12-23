"""
main.py — 懸浮動態歌詞主程式（PySide6）

執行：python main.py
"""

from __future__ import annotations

import json
import os
import sys
import threading

from PySide6.QtCore import (QCoreApplication, QEvent, QLibraryInfo, QObject, QPoint, QRectF, Qt, QTimer,
                            QTranslator, Signal)
from PySide6.QtGui import (QAction, QColor, QFont, QFontMetricsF, QIcon, QPainter,
                           QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import (QApplication, QColorDialog, QLabel, QMenu, QMessageBox, QProgressDialog,
                               QSystemTrayIcon, QWidget)

import re
import time

import applog
import autostart
import fullscreen
import build_info
import updater
import korean
import romaji

from lyrics import Lyrics, LyricsProvider, app_dir, clean_title, data_dir
from lyrics_picker import LyricsPicker
from media_info import MediaWatcher, NowPlaying
from settings_dialog import SettingsDialog
from song_offsets import SongOffsets

CONFIG_PATH = os.path.join(data_dir(), "config.json")
DEFAULT_CONFIG = {
    "x": None, "y": None,          # 視窗位置（None = 螢幕下方置中）
    "width": 900,                  # 視窗寬度
    "font_size": 30,               # 目前這句的字級（下一句自動取 0.6 倍）
    "bg_level": 1,                 # 背景深淺等級，對應 BG_ALPHAS
    "offset": 0.0,                 # 時間偏移（秒），正值 = 歌詞提早出現
    "locked": False,               # 鎖定 = 滑鼠穿透
    "karaoke": True,               # 卡拉 OK 逐字變色
    "hl_color": 0,                 # （舊版）變色顏色的預設編號，新版改用 hl_rgb
    "hl_rgb": "",                  # 卡拉 OK 變色顏色 #RRGGBB（空白 = 依 hl_color 的預設色）
    "text_color": "#FFFFFF",       # 歌詞文字顏色 #RRGGBB
    "romaji": True,                # 日文、韓文歌詞加註羅馬拼音
    "fit_bg": True,                # 背景貼合文字寬度（False = 固定為視窗寬度）
    "song_info": 1,                # 歌名列：0 不顯示、1 換歌時顯示幾秒、2 一直顯示
    "hide_fullscreen": True,       # 其他程式全螢幕（遊戲、影片、簡報）時自動隱藏
    "auto_update": True,           # 自動檢查更新（每 24 小時最多一次，只通知、不自動下載）
    "last_update_check": 0.0,      # 上次自動檢查更新的時間（Unix 秒）
    "notified_version": "",        # 已經通知過的新版本（同一版只通知一次）
}
AUTO_UPDATE_DELAY_MS = 60_000      # 啟動後等 1 分鐘再檢查（不拖慢開機、等網路連上）
AUTO_UPDATE_INTERVAL = 24 * 3600   # 兩次自動檢查至少間隔 24 小時
_VERSION_RE = re.compile(r"\d+\.\d+\.\d+")
BG_ALPHAS = [1, 90, 160, 220]      # 0 級用 alpha=1：肉眼看不見，但仍可以被滑鼠點到拖曳
BG_NAMES = ["全透明", "淡", "中", "深"]
SONG_INFO_MODES = ["不顯示", "換歌時", "一直顯示"]
SONG_INFO_SECONDS = 6.0            # 「換歌時」模式顯示幾秒（最後 1 秒淡出）
PAD_X, PAD_Y = 22, 8               # 背景框內的左右、上下留白
HL_COLORS = [("青", "#5FD8FF"), ("粉", "#FF7EB9"), ("金", "#FFD25E"), ("綠", "#7CF0A0"),
             ("橘", "#FF9F5A"), ("紫", "#B79CFF")]
TEXT_COLORS = [("白", "#FFFFFF"), ("米白", "#FFF4D6"), ("淡粉", "#FFD6E6"), ("淡藍", "#D3ECFF"),
               ("淡綠", "#D8F7DF"), ("黑", "#1E1E1E")]
WIDTH_PRESETS = [600, 800, 1000, 1200, 1600]
_HEX = re.compile(r"#[0-9A-Fa-f]{6}")
FONT_FAMILIES = ["Microsoft JhengHei UI", "Microsoft JhengHei", "Yu Gothic UI",
                 "Meiryo", "Segoe UI", "Noto Sans CJK TC", "sans-serif"]


def _read_json(path: str):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _sanitize(data) -> dict:
    """只接受本程式認得、型別也正確的欄位，其他一律忽略"""
    cfg = dict(DEFAULT_CONFIG)
    if not isinstance(data, dict):
        data = {}                                   # 沒有設定檔：一樣走完下面的補值與檢查
    for k, default in DEFAULT_CONFIG.items():
        v = data.get(k)
        if k in ("x", "y"):
            ok = v is None or (isinstance(v, int) and not isinstance(v, bool))
        elif isinstance(default, bool):
            ok = isinstance(v, bool)
        elif k == "notified_version":               # 版本號：只接受 1.2.3 格式
            ok = isinstance(v, str) and (v == "" or bool(_VERSION_RE.fullmatch(v)))
        elif isinstance(default, str):              # 顏色：只接受 #RRGGBB
            ok = isinstance(v, str) and (v == "" or bool(_HEX.fullmatch(v)))
        elif isinstance(default, int):
            ok = isinstance(v, int) and not isinstance(v, bool)
        else:
            ok = isinstance(v, (int, float)) and not isinstance(v, bool)
        if k in data and ok:
            cfg[k] = v
    # 數值限制在合理範圍，避免設定檔被改成極端值（例如字級 10 億）讓程式卡死
    cfg["font_size"] = max(12, min(96, cfg["font_size"]))
    cfg["width"] = max(300, min(4000, cfg["width"]))
    cfg["offset"] = max(-30.0, min(30.0, float(cfg["offset"])))
    cfg["bg_level"] %= len(BG_ALPHAS)
    cfg["hl_color"] %= len(HL_COLORS)
    if not cfg["hl_rgb"]:                           # 舊版設定：把預設編號換成顏色
        cfg["hl_rgb"] = HL_COLORS[cfg["hl_color"]][1]
    if not cfg["text_color"]:
        cfg["text_color"] = DEFAULT_CONFIG["text_color"]
    cfg["song_info"] %= len(SONG_INFO_MODES)
    cfg["last_update_check"] = float(cfg["last_update_check"])
    if not 0 <= cfg["last_update_check"] <= time.time() + 86400:   # 時間異常（例如改過系統時鐘）
        cfg["last_update_check"] = 0.0
    for k in ("x", "y"):
        if cfg[k] is not None and abs(cfg[k]) > 100_000:
            cfg[k] = None
    return cfg


def _migrate_old_files():
    """
    舊版把設定與快取放在 exe 旁邊。只有在確定是「本程式的檔案」時才複製到新位置，
    而且只複製、不修改也不刪除原檔。同資料夾裡別的程式的 config.json 絕對不碰。
    """
    old_dir = app_dir()
    if os.path.normcase(old_dir) == os.path.normcase(data_dir()):
        return
    old_cfg = _read_json(os.path.join(old_dir, "config.json"))
    if (not os.path.exists(CONFIG_PATH) and isinstance(old_cfg, dict) and old_cfg
            and set(old_cfg) <= set(DEFAULT_CONFIG)):
        save_config(_sanitize(old_cfg))
    new_cache = os.path.join(data_dir(), "lyrics_cache.json")
    old_cache = _read_json(os.path.join(old_dir, "lyrics_cache.json"))
    if (not os.path.exists(new_cache) and isinstance(old_cache, dict) and old_cache
            and all(isinstance(v, dict) and "synced" in v for v in old_cache.values())):
        with open(new_cache, "w", encoding="utf-8") as f:
            json.dump(old_cache, f, ensure_ascii=False)


def load_config() -> dict:
    return _sanitize(_read_json(CONFIG_PATH))


def save_config(cfg: dict):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except OSError as e:
        print("設定存檔失敗：", e)


class GlobalHotkey(QWidget):
    """
    Windows 全域快捷鍵：不管焦點在哪個視窗都能觸發。
    用一個「永遠不顯示」的隱藏視窗向系統註冊（RegisterHotKey）並接收 WM_HOTKEY。
    不用歌詞視窗本身，是因為切換鎖定會讓 Qt 重建歌詞視窗，註冊會跟著失效。
    """
    triggered = Signal()
    MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x0001, 0x0002, 0x4000
    WM_HOTKEY = 0x0312
    HOTKEY_ID = 0xB0C1

    def __init__(self, vk: int = ord("L")):
        super().__init__()
        self.ok = False
        if sys.platform != "win32":
            return
        import ctypes
        from ctypes import wintypes
        self._user32 = ctypes.windll.user32
        self._MSG = wintypes.MSG
        self._hwnd = int(self.winId())         # 建立原生視窗（不會顯示）
        self.ok = bool(self._user32.RegisterHotKey(
            self._hwnd, self.HOTKEY_ID, self.MOD_CONTROL | self.MOD_ALT | self.MOD_NOREPEAT, vk))
        if not self.ok:
            print("快捷鍵 Ctrl+Alt+L 註冊失敗（可能被其他程式佔用）")

    def nativeEvent(self, event_type, message):
        if self.ok and bytes(event_type) == b"windows_generic_MSG":
            msg = self._MSG.from_address(int(message))
            if msg.message == self.WM_HOTKEY and msg.wParam == self.HOTKEY_ID:
                self.triggered.emit()
                return True, 0
        return False, 0

    def unregister(self):
        if self.ok:
            self._user32.UnregisterHotKey(self._hwnd, self.HOTKEY_ID)
            self.ok = False


class LyricsLoader(QObject):
    """在背景執行緒查歌詞，查完用 Qt signal 送回 UI 執行緒"""
    loaded = Signal(str, object)    # (歌曲 key, Lyrics)
    notice = Signal(str)            # 要在系統匣跳出的提示訊息

    def __init__(self, want_romaji=lambda: True):
        super().__init__()
        self.provider = LyricsProvider()
        self.want_romaji = want_romaji  # 目前設定是否要顯示羅馬拼音

    def request(self, np: NowPlaying):
        def work():
            try:
                ly = self.provider.get(np.title, np.artist, np.album, np.duration)
            except Exception as e:     # 任何意外都不能讓程式掛掉
                print("取得歌詞失敗：", e)
                ly = Lyrics(source="error")
            try:
                # 日文歌：整首一次轉好羅馬拼音（只轉主歌詞，不含附帶的翻譯行）
                mains = [txt.split("\n", 1)[0] for _, txt in ly.lines]
                if romaji.is_japanese(mains) and self.want_romaji():
                    if not romaji.dictionary_ready() and romaji.available():
                        # 第一次遇到日文歌：先顯示歌詞，再下載詞典，下載完補上拼音
                        self.loaded.emit(np.key, ly)
                        self.notice.emit(f"第一次顯示羅馬拼音，正在下載日文詞典"
                                         f"（約 {romaji.DICT_SIZE_MB} MB，只需一次）…")
                        ok = romaji.download_dictionary()
                        self.notice.emit("日文詞典下載完成" if ok else "日文詞典下載失敗，稍後會再試")
                    ly.romaji = romaji.romanize_lines(mains)
                elif korean.is_korean(mains) and self.want_romaji():
                    ly.romaji = korean.romanize_lines(mains)     # 韓文照規則轉換，不需要詞典
            except Exception as e:
                print("羅馬拼音轉換失敗：", e)
            print(f"[歌詞] {np.title} / {np.artist} → {ly.source}，{len(ly.lines)} 行")
            self.loaded.emit(np.key, ly)
        threading.Thread(target=work, daemon=True).start()


class LyricsWindow(QWidget):
    def __init__(self, cfg: dict, watcher: MediaWatcher):
        super().__init__()
        self.cfg = cfg
        self.watcher = watcher
        self.loader = LyricsLoader(want_romaji=lambda: self.cfg["romaji"])
        self.loader.loaded.connect(self.on_lyrics_loaded)
        self.loader.notice.connect(self.notify)
        self.updates = UpdateController(self)
        self.offsets = SongOffsets()           # 每首歌各自的時間偏移
        self._settings: SettingsDialog | None = None

        self.track_key = ""
        self.lyrics: Lyrics | None = None
        self.cur_text, self.next_text = "", ""
        self.roma_text = ""            # 目前這句的羅馬拼音
        self.info_text = ""            # 歌名列「♪ 歌名 — 歌手」
        self.info_alpha = 0.0          # 歌名列透明度（換歌時模式會淡出）
        self._info_key, self._info_since = "", 0.0
        self.box = QRectF()            # 背景框目前位置（動畫中）
        self.box_target = QRectF()     # 背景框目標位置
        self.sung = None               # 卡拉 OK：目前這句已唱到第幾個字（None = 不變色）
        self.opacity, self.target_opacity = 0.0, 0.0
        self._drag_from: QPoint | None = None

        # 無邊框 + 永遠置頂 + 不出現在工作列（Tool）+ 透明背景
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)    # 出現時不搶焦點
        self.setWindowTitle("懸浮歌詞")
        self.setWindowOpacity(0.0)

        self._apply_geometry()
        self._apply_lock(self.cfg["locked"], show=False)
        self._build_tray()

        # 50ms 更新一次畫面（20 fps，足夠流暢且很省 CPU）
        self.timer = QTimer(self, interval=50, timeout=self.tick)
        self.timer.start()

    # ------------------------------------------------------------------ 版面
    def font_for(self, size: float, bold: bool) -> QFont:
        f = QFont()
        f.setFamilies(FONT_FAMILIES)
        f.setPixelSize(max(8, int(size)))
        f.setBold(bold)
        return f

    def _rows(self) -> list[tuple[str, float, float, str]]:
        """目前要顯示的每一列：(種類, 字級, 列高, 文字)"""
        fs = self.cfg["font_size"]
        rows = []
        if self.info_text:
            rows.append(("info", fs * 0.42, fs * 0.42 * 1.55, self.info_text))
        rows.append(("cur", fs, fs * 1.5, self.cur_text or ""))
        if self.roma_text:
            rows.append(("roma", fs * 0.55, fs * 0.55 * 1.45, self.roma_text))
        rows.append(("next", fs * 0.6, fs * 0.6 * 1.5, self.next_text or ""))
        return rows

    def _max_height(self) -> float:
        """所有列都出現時的高度（視窗本身用這個大小，背景框再依內容縮放）"""
        fs = self.cfg["font_size"]
        h = fs * 1.5 + fs * 0.6 * 1.5 + 2 * PAD_Y
        if self.cfg["song_info"]:
            h += fs * 0.42 * 1.55
        if self.cfg["romaji"]:
            h += fs * 0.55 * 1.45
        return h

    def _text_width(self, text: str, size: float, bold: bool) -> float:
        return QFontMetricsF(self.font_for(size, bold)).horizontalAdvance(text) + size / 4.5  # 含描邊

    def _update_box_target(self):
        """依目前文字算出背景框的目標大小（置中）"""
        rows = self._rows()
        W, H = self.width(), self.height()
        h = sum(r[2] for r in rows) + 2 * PAD_Y
        if self.cfg["fit_bg"]:
            content = max(self._text_width(t, size, kind == "cur") for kind, size, _, t in rows)
            w = min(W - 2, max(content + 2 * PAD_X, self.cfg["font_size"] * 6))
        else:
            w = W - 2
        self.box_target = QRectF((W - w) / 2, (H - h) / 2, w, h)

    def _animate_box(self) -> bool:
        """背景框往目標平滑移動；有變化時回傳 True"""
        if self.box.isNull():
            self.box = QRectF(self.box_target)
            return True
        cur = [self.box.x(), self.box.y(), self.box.width(), self.box.height()]
        tgt = [self.box_target.x(), self.box_target.y(), self.box_target.width(), self.box_target.height()]
        if all(abs(a - b) < 0.5 for a, b in zip(cur, tgt)):
            if cur != tgt:
                self.box = QRectF(self.box_target)
                return True
            return False
        nxt = [a + (b - a) * 0.3 for a, b in zip(cur, tgt)]
        self.box = QRectF(*nxt)
        return True

    def _apply_geometry(self):
        h = int(self._max_height() + 2)
        self.resize(self.cfg["width"], h)
        self._update_box_target()      # 大小改變後，背景框直接跳到新位置
        self.box = QRectF(self.box_target)
        if self.cfg["x"] is None:
            scr = QApplication.primaryScreen().availableGeometry()
            self.move(scr.center().x() - self.width() // 2, scr.bottom() - h - 60)
        else:
            self.move(self.cfg["x"], self.cfg["y"])
            self._ensure_on_screen()

    def _ensure_on_screen(self):
        """換了螢幕配置後，避免視窗跑到看不到的地方"""
        if QApplication.screenAt(self.geometry().center()) is None:
            self.cfg["x"] = None
            self._apply_geometry()

    # ------------------------------------------------------------------ 每格更新
    def tick(self):
        np = self.watcher.get()

        if np is not None and np.key != self._info_key:
            self._info_key, self._info_since = np.key, time.monotonic()   # 換歌：歌名列重新計時

        if np is not None and np.key != self.track_key:
            # 換歌 → 重新抓歌詞
            self.track_key = np.key
            self.lyrics = None
            self.loader.request(np)
            self._sync_settings()

        if np is None:
            cur, roma, nxt, sung = "", "", "", None
            self.target_opacity = 0.0             # 沒有媒體 → 淡出
        else:
            cur, roma, nxt, sung = self.compute_lines(np)
            self.target_opacity = 1.0 if np.playing else 0.45   # 暫停 → 變淡
        if self.fullscreen_active():
            self.target_opacity = 0.0             # 其他程式全螢幕 → 淡出，離開全螢幕再淡入

        # 淡入淡出
        if abs(self.opacity - self.target_opacity) > 0.01:
            step = 0.08 if self.target_opacity > self.opacity else -0.04
            self.opacity = min(1.0, max(0.0, self.opacity + step))
            if (step > 0) == (self.opacity > self.target_opacity):
                self.opacity = self.target_opacity
            self.setWindowOpacity(self.opacity)
        if self.opacity > 0 and not self.isVisible():
            self.show()
        elif self.opacity <= 0 and self.isVisible():
            self.hide()

        # 文字變了、或變色進度前進超過 0.02 個字才重畫，暫停時不會一直重畫
        moved = (sung is None) != (self.sung is None) or (
            sung is not None and abs(sung - self.sung) > 0.02)
        info, info_alpha = self.compute_info(np, cur)
        changed = (cur, roma, nxt, info) != (self.cur_text, self.roma_text, self.next_text, self.info_text)
        if changed or moved or abs(info_alpha - self.info_alpha) > 0.02:
            self.cur_text, self.roma_text, self.next_text, self.sung = cur, roma, nxt, sung
            self.info_text, self.info_alpha = info, info_alpha
            if changed:
                self._update_box_target()
            self.update()
        if self._animate_box():
            self.update()

    def fullscreen_active(self) -> bool:
        """其他程式是否在歌詞所在的螢幕上全螢幕（每 0.5 秒查一次，結果暫存）"""
        if not self.cfg["hide_fullscreen"]:
            return False
        now = time.monotonic()
        if now - getattr(self, "_fs_at", -1.0) >= 0.5:
            self._fs_at = now
            try:
                own_mon = fullscreen.monitor_of(int(self.winId()))
                active = fullscreen.is_fullscreen(fullscreen.query_foreground(), os.getpid(), own_mon)
            except (OSError, AttributeError, ValueError) as e:
                print("全螢幕偵測失敗：", e)
                active = False
            if active != getattr(self, "_fs_active", False):
                print("[全螢幕] " + ("偵測到全螢幕程式，隱藏歌詞" if active else "離開全螢幕，恢復顯示"))
            self._fs_active = active
        return self._fs_active

    def compute_info(self, np: NowPlaying | None, cur: str) -> tuple[str, float]:
        """歌名列的文字與透明度"""
        mode = self.cfg["song_info"]
        if np is None or mode == 0 or (cur or "").startswith("♪ "):
            return "", 0.0             # 大字已經在顯示歌名時，不重複顯示
        alpha = 1.0
        if mode == 1:
            left = SONG_INFO_SECONDS - (time.monotonic() - self._info_since)
            if left <= 0:
                return "", 0.0
            alpha = min(1.0, left)     # 最後 1 秒淡出
        title = clean_title(np.title, np.artist)
        artist = re.sub(r"\s*-\s*Topic$", "", np.artist, flags=re.I)
        return "♪ " + title + (f" — {artist}" if artist else ""), alpha

    def compute_lines(self, np: NowPlaying) -> tuple[str, str, str, float | None]:
        """回傳 (大字, 羅馬拼音, 小字, 大字已唱到第幾個字；None 表示不變色)"""
        title = f"♪ {np.title}" + (f" — {np.artist}" if np.artist else "")
        ly = self.lyrics
        if ly is None:
            return title, "", "搜尋歌詞中…", None
        if not ly.synced:
            hint = {"error": "歌詞查詢失敗（網路？）"}.get(
                ly.source, "僅有純文字歌詞" if ly.plain else "找不到同步歌詞")
            return title, "", hint, None
        t = np.position + self.cfg["offset"] + self.offsets.get(np.title, np.artist, np.duration)
        i = ly.index_at(t)
        cur = ly.lines[i][1] if i >= 0 else title
        sung = ly.sung_chars(i, t) if (self.cfg["karaoke"] and i >= 0) else None
        # 同時間戳的第二行起是附帶的翻譯或拼音
        main_line, _, sub = cur.partition("\n")
        subs = [x for x in sub.split("\n") if x and x != main_line]
        if not main_line:
            sung = None                # 空白行（間奏）顯示 ♪，不變色

        # 羅馬拼音：歌詞檔本來就附拼音就用它（人工校對過），否則用自動轉換的
        roma = ""
        if self.cfg["romaji"] and i >= 0 and main_line:
            is_roman = korean.is_roman if korean.has_hangul(main_line) else romaji.is_romaji
            latin = [x for x in subs if is_roman(x)]
            if latin:
                roma = latin[0]
                subs.remove(latin[0])
            elif i < len(ly.romaji):
                roma = ly.romaji[i]
        if subs:                       # 還有翻譯 → 小字顯示翻譯
            return main_line, roma, " / ".join(subs), sung
        # 否則小字顯示下一句（跳過空白行，只取主歌詞）
        nxt = ""
        for _, txt in ly.lines[i + 1:]:
            if txt:
                nxt = txt.split("\n", 1)[0]
                break
        return (main_line or "♪"), roma, nxt, sung

    def on_lyrics_loaded(self, key: str, ly: Lyrics):
        if key == self.track_key:      # 避免舊歌的結果蓋掉新歌
            self.lyrics = ly
            self.cur_text = None       # 強制重畫

    # ------------------------------------------------------------------ 繪圖
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        r = QRectF(self.rect())

        alpha = BG_ALPHAS[self.cfg["bg_level"] % len(BG_ALPHAS)]
        if self.box.isNull():
            self._update_box_target()
            self.box = QRectF(self.box_target)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(15, 15, 20, alpha))
        p.drawRoundedRect(self.box, 14, 14)

        w = r.width() - 2 * PAD_X      # 文字可用寬度（太長會自動縮小）
        y = self.box.y() + PAD_Y
        hl = QColor(self.cfg["hl_rgb"])
        base = QColor(self.cfg["text_color"])

        def col(alpha: int) -> QColor:
            c = QColor(base)
            c.setAlpha(alpha)
            return c
        for kind, size, hh, text in self._rows():
            box = QRectF(PAD_X, y, w, hh)
            if kind == "info":                           # 歌名：最小字、淡色
                self._draw_text(p, text, box, size, False, col(int(170 * self.info_alpha)))
            elif kind == "cur":                          # 目前這句：大字、卡拉 OK 變色
                self._draw_text(p, text, box, size, True, col(255), sung=self.sung, hl=hl)
            elif kind == "roma":                         # 羅馬拼音：依大字的進度等比例變色
                sung = None
                if self.sung is not None and self.cur_text:
                    sung = len(text) * min(1.0, self.sung / len(self.cur_text))
                self._draw_text(p, text, box, size, False, col(215), sung=sung, hl=hl)
            else:                                        # 下一句 / 翻譯：小字、淡色
                self._draw_text(p, text, box, size, False, col(150))
            y += hh

    def _draw_text(self, p: QPainter, text: str, box: QRectF, size: float, bold: bool,
                   color: QColor, sung: float | None = None, hl: QColor | None = None):
        if not text:
            return
        font = self.font_for(size, bold)
        w = QFontMetricsF(font).horizontalAdvance(text)
        if w > box.width():                    # 太長就縮小字級塞進一行
            font = self.font_for(size * box.width() / w, bold)
            w = QFontMetricsF(font).horizontalAdvance(text)
        fm = QFontMetricsF(font)
        x = box.x() + (box.width() - w) / 2
        y = box.y() + (box.height() + fm.ascent() - fm.descent()) / 2

        # 先畫黑色描邊再填字，透明背景時也看得清楚
        path = QPainterPath()
        path.addText(x, y, font, text)
        p.setBrush(Qt.NoBrush)
        # 描邊顏色跟著文字深淺自動切換：淺色字配黑邊、深色字配白邊
        edge = QColor(0, 0, 0) if color.lightnessF() > 0.45 else QColor(255, 255, 255)
        edge.setAlpha(min(200, color.alpha()))
        p.setPen(QPen(edge, max(2.0, size / 9),
                      Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawPath(path)

        # 卡拉 OK：已唱的部分用顏色蓋上去（用裁切矩形，邊界落在字的中間也能平滑推進）
        if sung is not None and hl is not None and sung > 0:
            k = min(int(sung), len(text))
            hx = fm.horizontalAdvance(text[:k])
            if k < len(text):
                hx += fm.horizontalAdvance(text[k]) * (sung - k)
            p.save()
            p.setClipRect(QRectF(x - 4, box.y(), hx + 4, box.height()))
            p.setBrush(hl)
            p.drawPath(path)
            p.restore()

    # ------------------------------------------------------------------ 拖曳
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.box.contains(e.position()):
            self._drag_from = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag_from is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag_from)

    def mouseReleaseEvent(self, e):
        if self._drag_from is not None:
            self._drag_from = None
            self.cfg["x"], self.cfg["y"] = self.x(), self.y()
            save_config(self.cfg)

    def contextMenuEvent(self, e):
        menu = self.build_menu()
        menu.exec(e.globalPos())
        menu.deleteLater()

    # ------------------------------------------------------------------ 選單
    def build_menu(self, m: QMenu | None = None) -> QMenu:
        """建立右鍵選單；傳入既有選單時就直接填進去（系統匣用）"""
        m = m if m is not None else QMenu(self)
        c = self.cfg

        def act(text, fn, checked=None):
            a = QAction(text, m)
            if checked is not None:
                a.setCheckable(True)
                a.setChecked(checked)
            a.triggered.connect(fn)
            m.addAction(a)

        np = self.watcher.get()
        so = self.song_offset()
        for text, d in ((f"這首歌提早 0.5 秒（目前 {so:+.1f}s）", +0.5), ("這首歌延後 0.5 秒", -0.5),
                        ("這首歌偏移歸零", None)):
            a = QAction(text, m)
            a.setEnabled(np is not None)
            a.triggered.connect(lambda _=False, d=d: self.change_offset(d))
            m.addAction(a)
        m.addSeparator()
        act("鎖定位置（滑鼠穿透）　Ctrl+Alt+L", lambda on: self._apply_lock(on), checked=c["locked"])
        pick = QAction("選擇歌詞版本…（手動修正）", m)
        pick.setEnabled(self.watcher.get() is not None)
        pick.triggered.connect(self.open_picker)
        m.addAction(pick)
        act("重新抓取歌詞", self.refetch)
        m.addSeparator()
        act("設定…", self.open_settings)
        m.addSeparator()
        new = self.updates.available
        act(f"更新到 v{new['version']}…（有新版）" if new else "檢查更新…", self.updates.check)
        act(f"關於懸浮歌詞（{version_text()}）", self.show_about)
        m.addSeparator()
        act("結束", QApplication.quit)
        return m

    def set_width(self, w: int):
        """改變視窗（最大）寬度，以視窗中心為基準，位置不會跳"""
        scr = (self.screen() or QApplication.primaryScreen()).availableGeometry()
        w = max(300, min(scr.width(), int(w)))
        center = self.x() + self.width() / 2
        self.cfg["width"] = w
        self.cfg["x"], self.cfg["y"] = int(center - w / 2), self.y()
        self._apply_geometry()
        save_config(self.cfg)
        self.update()

    def set_font_size(self, v: int):
        self.cfg["font_size"] = max(12, min(96, int(v)))
        self.cfg["x"], self.cfg["y"] = self.x(), self.y()
        self._apply_geometry()
        save_config(self.cfg)
        self.update()

    def toggle_romaji(self, on):
        self.cfg["romaji"] = bool(on)
        self.cfg["x"], self.cfg["y"] = self.x(), self.y()
        self._apply_geometry()         # 拼音列會改變視窗高度
        self.set_cfg("romaji", bool(on))
        if on and self.lyrics is not None and not self.lyrics.romaji:
            self.track_key = ""        # 下一格重新載入這首歌

    def notify(self, text: str, ms: int = 2500, on_click=None):
        """系統匣通知；on_click：使用者點這則通知時要做的事"""
        self._notify_action = on_click
        self.tray.showMessage("懸浮歌詞", text, QSystemTrayIcon.Information, ms)

    def _on_message_clicked(self):
        action, self._notify_action = getattr(self, "_notify_action", None), None
        if action is not None:
            action()

    def set_song_info(self, mode: int):
        self.cfg["song_info"] = int(mode) % len(SONG_INFO_MODES)
        self._info_since = time.monotonic()      # 切換後立刻看得到效果
        self.cfg["x"], self.cfg["y"] = self.x(), self.y()
        self._apply_geometry()                   # 歌名列會改變最大高度
        self.set_cfg("song_info", self.cfg["song_info"])

    def set_cfg(self, key: str, value):
        self.cfg[key] = value
        save_config(self.cfg)
        self._update_box_target()
        self.sung = -1.0               # 強制下一格重畫
        self.update()

    def set_bg_level(self, level: int):
        self.cfg["bg_level"] = int(level) % len(BG_ALPHAS)
        save_config(self.cfg)
        self.update()

    # ---- 時間偏移：實際偏移 = 基準（設定檔 offset）+ 這首歌的偏移 ----
    def song_offset(self) -> float:
        np = self.watcher.get()
        return self.offsets.get(np.title, np.artist, np.duration) if np else 0.0

    def set_song_offset(self, v: float) -> float:
        np = self.watcher.get()
        if np is None:
            return 0.0
        return self.offsets.set(np.title, np.artist, np.duration, v)

    def set_global_offset(self, v: float):
        self.cfg["offset"] = round(max(-30.0, min(30.0, float(v))), 1)
        save_config(self.cfg)

    def change_offset(self, d):
        """右鍵選單：調整這首歌的偏移（d=None 歸零）"""
        if self.watcher.get() is None:
            return
        v = self.set_song_offset(0.0 if d is None else self.song_offset() + d)
        base = f"（另有基準偏移 {self.cfg['offset']:+.1f} 秒）" if self.cfg["offset"] else ""
        self.tray.showMessage("懸浮歌詞", f"這首歌的時間偏移 {v:+.1f} 秒{base}",
                              QSystemTrayIcon.Information, 1500)
        self._sync_settings()

    # ---- 設定視窗 ----
    def open_settings(self):
        if self._settings is not None:
            self._settings.raise_()
            self._settings.activateWindow()
            return
        self._settings = SettingsDialog(self)
        self._settings.destroyed.connect(lambda *_: setattr(self, "_settings", None))
        self._settings.show()
        self._settings.raise_()
        self._settings.activateWindow()

    def _sync_settings(self):
        if getattr(self, "_settings", None) is not None:
            try:
                self._settings.sync()
            except RuntimeError:       # 視窗剛被關掉
                self._settings = None

    def refetch(self):
        """刪掉這首歌的快取並重查"""
        np = self.watcher.get()
        if np is None:
            return
        self.loader.provider.forget(np.title, np.artist, np.duration)   # 手動選的版本保留
        self.track_key = ""

    def open_picker(self):
        """手動修正歌詞：開啟「選擇歌詞版本」視窗（非強制回應，歌詞照常播放）"""
        np = self.watcher.get()
        if np is None:
            return
        if getattr(self, "_picker", None) is not None:
            try:
                self._picker.close()
            except RuntimeError:       # 已經被刪除
                pass

        def changed(msg: str):
            self.notify(msg)
            self.track_key = ""        # 下一次 tick 會重新載入這首歌的歌詞

        self._picker = LyricsPicker(self.loader.provider, np, changed)
        self._picker.destroyed.connect(lambda *_: setattr(self, "_picker", None))
        self._picker.show()
        self._picker.raise_()
        self._picker.activateWindow()

    def show_about(self):
        commit = f"（commit {build_info.COMMIT[:7]}）" if build_info.COMMIT else ""
        date = f"<br>建置日期：{build_info.BUILD_DATE}" if build_info.BUILD_DATE else ""
        url = f"https://github.com/{updater.REPO}"
        box = _top_box(QMessageBox.Information, "關於懸浮歌詞",
                       f"<h3>懸浮歌詞 FloatingLyrics</h3>"
                       f"版本：{version_text()}{commit}{date}<br>"
                       f"作者：Chadliu123<br>"
                       f"專案網址：<a href='{url}'>{url}</a><br><br>"
                       f"授權：MIT License；第三方元件授權見程式資料夾的 licenses<br>"
                       f"歌詞來源：<a href='https://lrclib.net'>LRCLIB</a>（社群歌詞資料庫）")
        box.exec()

    def toggle_autostart(self, on: bool):
        try:
            autostart.set_enabled(bool(on))
        except OSError as e:
            self.notify(f"設定開機自動啟動失敗：{e}", 4000)
            return
        self.notify("已開啟開機自動啟動，下次登入 Windows 時會自動執行" if on
                    else "已關閉開機自動啟動")

    def toggle_lock(self):
        """快捷鍵 / 雙擊系統匣圖示：切換鎖定，並跳出提示"""
        self._apply_lock(not self.cfg["locked"])
        self.notify("已鎖定（滑鼠穿透）" if self.cfg["locked"] else "已解鎖，可以拖曳和按右鍵", 1500)

    def _apply_lock(self, locked: bool, show: bool = True):
        """鎖定時整個視窗讓滑鼠穿透；解鎖方式：系統匣選單、雙擊系統匣圖示、Ctrl+Alt+L"""
        self.cfg["locked"] = bool(locked)
        self.setWindowFlag(Qt.WindowTransparentForInput, self.cfg["locked"])
        if show and self.opacity > 0:
            self.show()                # 改 window flag 後 Qt 會把視窗藏起來，要重新 show
        save_config(self.cfg)
        self._sync_settings()

    # ------------------------------------------------------------------ 系統匣
    def _build_tray(self):
        pm = QPixmap(64, 64)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(255, 60, 90))
        p.setPen(Qt.NoPen)
        p.drawEllipse(2, 2, 60, 60)
        p.setPen(QColor("white"))
        p.setFont(self.font_for(40, True))
        p.drawText(pm.rect(), Qt.AlignCenter, "♪")
        p.end()
        self.tray = QSystemTrayIcon(QIcon(pm), self)
        self.tray.setToolTip(f"懸浮歌詞 {version_text()}\n右鍵：選單\n雙擊或 Ctrl+Alt+L：鎖定／解鎖")
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.messageClicked.connect(self._on_message_clicked)
        # 每次打開都重建選單，讓勾選狀態、數值保持最新
        self._tray_menu = QMenu()
        self._tray_menu.aboutToShow.connect(self._refresh_tray_menu)
        self.tray.setContextMenu(self._tray_menu)
        self.tray.show()

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.DoubleClick:
            self.toggle_lock()

    def _refresh_tray_menu(self):
        self._tray_menu.clear()
        self.build_menu(self._tray_menu)


def version_text() -> str:
    return "開發版" if build_info.VERSION == "dev" else f"v{build_info.VERSION}"


def _top_box(icon, title: str, text: str, buttons=QMessageBox.Ok) -> QMessageBox:
    """永遠置頂的訊息框（不然會被置頂的歌詞視窗蓋住）"""
    box = QMessageBox(icon, f"懸浮歌詞 — {title}", text, buttons)
    box.setWindowFlags(box.windowFlags() | Qt.WindowStaysOnTopHint)
    box.setTextFormat(Qt.RichText)
    label = box.findChild(QLabel, "qt_msgbox_label")
    if label is not None:                   # 讓訊息裡的網址可以點開
        label.setTextInteractionFlags(Qt.TextBrowserInteraction)
        label.setOpenExternalLinks(True)
        label.setMinimumWidth(380)
    return box


class UpdateController(QObject):
    """右鍵選單「檢查更新」：查版本 → 詢問 → 下載（進度條）→ 交給新版完成更新"""
    checked = Signal(object, str)        # (版本資訊 dict 或 None, 錯誤訊息)
    auto_checked = Signal(object, str)   # 自動檢查的結果
    progress = Signal(int, int)          # (已下載, 總大小)
    ready = Signal(str, str)             # (新版資料夾, 錯誤訊息)

    def __init__(self, win: "LyricsWindow"):
        super().__init__(win)
        self.win = win
        self.busy = False
        self._cancel = False
        self.available: dict | None = None    # 自動檢查發現的新版
        self.dialog: QProgressDialog | None = None
        # 自動檢查更新：啟動 1 分鐘後檢查一次，之後每小時看看是否已滿 24 小時
        self.auto_timer = QTimer(self, interval=3600_000, timeout=self.auto_check)
        if updater.frozen():
            QTimer.singleShot(AUTO_UPDATE_DELAY_MS, self.auto_check)
            self.auto_timer.start()
        self.checked.connect(self._on_checked)
        self.auto_checked.connect(self._on_auto_checked)
        self.progress.connect(self._on_progress)
        self.ready.connect(self._on_ready)

    def check(self):
        """手動檢查（右鍵選單）"""
        if self.busy:
            return
        self.busy = True
        self.win.notify("正在檢查更新…", 1500)
        self._run_check(self.checked)

    def _run_check(self, signal):
        def work():
            try:
                signal.emit(updater.check(), "")
            except updater.UpdateError as e:
                signal.emit(None, str(e))
            except Exception as e:      # 任何意外都不能讓程式掛掉
                signal.emit(None, f"檢查更新失敗：{e!r}")
        threading.Thread(target=work, daemon=True).start()

    def auto_due(self, now: float | None = None) -> bool:
        cfg = self.win.cfg
        now = time.time() if now is None else now
        return bool(cfg["auto_update"]) and now - cfg["last_update_check"] >= AUTO_UPDATE_INTERVAL

    def auto_check(self):
        """背景自動檢查：有新版只跳通知，不打斷使用者；失敗只寫記錄檔"""
        if self.busy or not self.auto_due():
            return
        self.win.cfg["last_update_check"] = time.time()
        save_config(self.win.cfg)
        print("[更新] 自動檢查更新")
        self._run_check(self.auto_checked)

    def _on_auto_checked(self, info, err: str):
        if err:
            print("[更新] 自動檢查失敗：", err)
            return
        if not updater.is_newer(info["version"], build_info.VERSION):
            print(f"[更新] 已是最新版本 {version_text()}")
            return
        self.available = info
        print(f"[更新] 發現新版本 v{info['version']}")
        if self.win.cfg["notified_version"] == info["version"]:
            return                      # 這一版已經通知過，只在選單顯示
        self.win.cfg["notified_version"] = info["version"]
        save_config(self.win.cfg)
        self.win.notify(f"有新版本 v{info['version']}（目前 {version_text()}）\n點這則通知即可更新",
                        10000, on_click=self.offer)

    def offer(self):
        """點了「有新版本」的通知：直接進入詢問是否更新的步驟"""
        if self.busy or self.available is None:
            return
        self.busy = True
        self._on_checked(self.available, "")

    def _on_checked(self, info, err: str):
        if err:
            self.busy = False
            _top_box(QMessageBox.Warning, "檢查更新", err).exec()
            return
        cur = version_text()
        newer = updater.is_newer(info["version"], build_info.VERSION)
        self.available = info if newer else None
        if not newer and build_info.VERSION != "dev":
            self.busy = False
            _top_box(QMessageBox.Information, "檢查更新",
                     f"目前已是最新版本（{cur}）。").exec()
            return
        size = f"{info['size'] / 1024 / 1024:.1f} MB" if info["size"] else ""
        head = (f"有新版本：<b>v{info['version']}</b>（{info['date']}）<br>"
                f"目前版本：{cur}<br><br>")
        if not updater.frozen():
            self.busy = False
            _top_box(QMessageBox.Information, "檢查更新",
                     head + "目前是從原始碼執行，請用 <code>git pull</code> 更新，"
                     f"或到 <a href='{info['page']}'>發布頁面</a> 下載 exe 版。").exec()
            return
        if not updater.can_write(updater.install_dir()):
            self.busy = False
            _top_box(QMessageBox.Warning, "檢查更新",
                     head + "程式所在的資料夾沒有寫入權限（例如放在 Program Files），無法自動更新。<br>"
                     f"請到 <a href='{info['page']}'>發布頁面</a> 手動下載，"
                     "或把程式資料夾搬到「文件」等一般資料夾。").exec()
            return
        box = _top_box(QMessageBox.Question, "檢查更新",
                       head + f"要現在下載並更新嗎？（約 {size}）<br>"
                       "更新完成後程式會自動重新開啟，設定與歌詞快取都會保留。",
                       QMessageBox.Yes | QMessageBox.No)
        box.button(QMessageBox.Yes).setText("下載並更新")
        box.button(QMessageBox.No).setText("稍後")
        if box.exec() != QMessageBox.Yes:
            self.busy = False
            return
        self._start_download(info)

    def _start_download(self, info: dict):
        self._cancel = False
        dlg = QProgressDialog(f"正在下載 v{info['version']}…", "取消", 0, 100)
        dlg.setWindowTitle("懸浮歌詞 — 更新")
        dlg.setWindowFlags(dlg.windowFlags() | Qt.WindowStaysOnTopHint)
        dlg.setMinimumDuration(0)
        dlg.setAutoClose(False)
        dlg.setAutoReset(False)
        dlg.canceled.connect(lambda: setattr(self, "_cancel", True))
        dlg.show()
        self.dialog = dlg

        def work():
            try:
                z = updater.download(info, lambda d, t: self.progress.emit(d, t), lambda: self._cancel)
                self.ready.emit(updater.extract(z), "")
            except updater.UpdateError as e:
                self.ready.emit("", str(e))
            except Exception as e:
                self.ready.emit("", f"更新失敗：{e!r}")
        threading.Thread(target=work, daemon=True).start()

    def _on_progress(self, done: int, total: int):
        if self.dialog is not None:
            self.dialog.setValue(int(done * 100 / total) if total else 0)
            self.dialog.setLabelText(f"正在下載… {done / 1024 / 1024:.1f}"
                                     + (f" / {total / 1024 / 1024:.1f} MB" if total else " MB"))

    def _on_ready(self, new_dir: str, err: str):
        if self.dialog is not None:
            self.dialog.close()
            self.dialog = None
        self.busy = False
        if err:
            if err != "已取消下載":
                _top_box(QMessageBox.Warning, "更新", err).exec()
            return
        try:
            updater.launch_finisher(new_dir)
        except OSError as e:
            _top_box(QMessageBox.Warning, "更新", f"無法啟動新版：{e}").exec()
            return
        save_config(self.win.cfg)
        QApplication.quit()             # 舊程式結束後，新版會把檔案複製過來並重新開啟


def selftest() -> int:
    """
    自我檢查（給自動打包流程用）：FloatingLyrics.exe --selftest
    檢查 SMTC、Qt、歌詞模組能否載入，結果寫到 exe 旁邊的 selftest.txt 後結束。
    """
    import asyncio
    from media_info import _import_manager
    lines, ok = [], True
    try:
        Manager = _import_manager()

        async def list_sessions():
            m = await Manager.request_async()
            return [s.source_app_user_model_id for s in m.get_sessions()]
        lines.append(f"SMTC OK, sessions={asyncio.run(list_sessions())}")
    except Exception as e:
        ok = False
        lines.append(f"SMTC FAIL: {e!r}")
    try:
        app = QApplication.instance() or QApplication(sys.argv)
        win = LyricsWindow(dict(DEFAULT_CONFIG), MediaWatcher())
        win.paintEvent(None)
        LyricsPicker(win.loader.provider, NowPlaying("selftest", "", "", "", 0, 0, False),
                     lambda _: None).close()
        SettingsDialog(win).close()
        lines.append(f"Qt OK, fonts={win.font_for(20, False).families()}")
    except Exception as e:
        ok = False
        lines.append(f"Qt FAIL: {e!r}")
    if not romaji.dictionary_ready():
        lines.append(f"Romaji dictionary download: {romaji.download_dictionary()}")
    r = romaji.to_romaji("君の名は")
    if r.startswith("kimi"):
        lines.append(f"Romaji OK: 君の名は → {r}")
    else:
        ok = False
        lines.append(f"Romaji FAIL: {r!r} ({romaji._error})")
    import lyrics as _ly
    if _ly.yaml is None:
        ok = False
        lines.append("YAML FAIL: PyYAML 沒有打包進來")
    else:
        lrc, word = _ly.enhance_synced({
            "syncedLyrics": "[00:01.00]ab",
            "lyricsfile": "lines:\n- text: ab\n  start_ms: 1000\n  end_ms: 1500\n  words:\n"
                          "  - text: a\n    start_ms: 1000\n  - text: b\n    start_ms: 1200\n"})
        good = word and "<00:01.20>b" in lrc
        ok = ok and good
        lines.append(f"Word sync {'OK' if good else 'FAIL'}: {lrc!r} "
                     f"(CSafeLoader={_ly._YamlLoader.__name__})")
    if autostart.supported():   # 開關各一次，最後恢復原狀
        try:
            before = autostart.registered_command()
            autostart.set_enabled(True)
            on = autostart.is_enabled() and autostart.registered_command() == autostart.command()
            autostart.set_enabled(False)
            off = not autostart.is_enabled()
            if before is not None:
                autostart.set_enabled(True)
            good = on and off
            ok = ok and good
            lines.append(f"Autostart {'OK' if good else 'FAIL'}: {autostart.command()}")
        except OSError as e:
            ok = False
            lines.append(f"Autostart FAIL: {e!r}")
    try:
        applog.log.info("selftest")
        for h in applog.log.handlers:
            h.flush()
        good = os.path.getsize(applog.log_path()) > 0
        lines.append(f"Log {'OK' if good else 'FAIL'}: {applog.log_path()}")
        ok = ok and good
    except OSError as e:
        ok = False
        lines.append(f"Log FAIL: {e!r}")
    try:   # 全螢幕偵測只記錄結果（CI 機器的前景視窗不固定）
        fg = fullscreen.query_foreground()
        lines.append(f"Fullscreen query OK: {fg.cls if fg else None}")
    except Exception as e:
        ok = False
        lines.append(f"Fullscreen query FAIL: {e!r}")
    k = korean.to_roman("같이 있어요")
    if k == "gachi isseoyo":
        lines.append(f"Korean OK: {k}")
    else:
        ok = False
        lines.append(f"Korean FAIL: {k!r}")
    lines.append(f"Version: {build_info.VERSION} {build_info.COMMIT[:7]} {build_info.BUILD_DATE}")
    try:   # 更新檢查只記錄結果：發布可能正在進行中
        info = updater.check()
        lines.append(f"Update check OK: latest v{info['version']} size={info['size']}")
    except Exception as e:
        lines.append(f"Update check: {e}")
    tr = QTranslator()
    lines.append(f"Translation zh_TW loaded: "
                 f"{tr.load('qtbase_zh_TW', QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath))}")
    try:   # 快捷鍵只記錄結果：CI 機器的桌面環境不一定允許註冊，不列入成敗
        hk = GlobalHotkey()
        lines.append(f"Hotkey Ctrl+Alt+L registered: {hk.ok}")
        hk.unregister()
    except Exception as e:
        lines.append(f"Hotkey error: {e!r}")
    lines.append("RESULT: " + ("PASS" if ok else "FAIL"))
    with open(os.path.join(app_dir(), "selftest.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return 0 if ok else 1


def hard_exit(code: int):
    """
    主動收尾後直接結束程序。
    讓 Python 在結束時自己回收還在的 Qt 視窗與系統匣圖示，回收順序不固定，
    Windows 上偶爾會在 Qt 的 C++ 解構階段當掉（設定都已存好，但會留下錯誤碼甚至殘影圖示）。
    """
    import logging
    app = QApplication.instance()
    if app is not None:
        for w in app.topLevelWidgets():
            for tray in w.findChildren(QSystemTrayIcon):
                tray.hide()             # 不留下「殘影」系統匣圖示
            w.close()
        # 設成「關閉時自動刪除」的視窗（設定、選擇歌詞版本）在這裡真正刪掉；
        # 留到程序結束才刪，新版 Windows 會偵測到重複釋放記憶體而強制終止程式
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()
    logging.shutdown()
    for f in (sys.stdout, sys.stderr):
        try:
            f.flush()
        except (AttributeError, OSError, ValueError):
            pass
    os._exit(code)


def already_running() -> bool:
    """
    只允許開一個：同時開兩個會互相覆寫設定與快取、搶同一個快捷鍵。
    用 Windows 具名 Mutex 判斷（程式結束時系統會自動釋放）。
    """
    if sys.platform != "win32":
        return False
    import ctypes
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    global _instance_mutex                  # 保持參考，程式執行期間都不釋放
    _instance_mutex = kernel32.CreateMutexW(None, False, "Local\\FloatingLyrics.SingleInstance")
    return kernel32.GetLastError() == 183   # ERROR_ALREADY_EXISTS


def main():
    try:
        applog.setup()                      # print 與未處理的錯誤都寫進記錄檔
    except OSError as e:
        print("記錄檔無法建立：", e)
    if "--selftest" in sys.argv:
        hard_exit(selftest())
    if len(sys.argv) >= 4 and sys.argv[1] == "--finish-update":
        # 自動更新的最後一步（由新版 exe 執行）：不開視窗，複製完檔案就重新開啟程式
        sys.exit(updater.finish_update(sys.argv[2], int(sys.argv[3])))
    if already_running():
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, "懸浮歌詞已經在執行中了。\n請看工作列右下角的 ♪ 圖示。",
                                         "懸浮歌詞", 0x40)
        sys.exit(0)
    # 高 DPI 下字型邊緣比較銳利
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    # Qt 內建對話框（例如調色盤）顯示繁體中文
    translator = QTranslator(app)
    if translator.load("qtbase_zh_TW", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)
    app.setQuitOnLastWindowClosed(False)    # 視窗隱藏時不要自動結束

    try:
        _migrate_old_files()
    except OSError as e:
        print("舊設定搬移失敗：", e)
    try:
        autostart.refresh_path()            # 程式搬過位置時，更新開機啟動的路徑
    except OSError as e:
        print("更新開機啟動路徑失敗：", e)
    watcher = MediaWatcher()
    watcher.start()
    win = LyricsWindow(load_config(), watcher)
    hotkey = GlobalHotkey()
    hotkey.triggered.connect(win.toggle_lock)
    if sys.platform == "win32" and not hotkey.ok:
        win.notify("快捷鍵 Ctrl+Alt+L 被其他程式佔用，請改用雙擊系統匣圖示來鎖定／解鎖", 4000)
    if "--updated" in sys.argv:
        win.notify(f"已更新到 {version_text()}", 4000)
    if updater.frozen():
        QTimer.singleShot(15000, updater.cleanup)   # 清掉上次更新留下的暫存檔
    app.aboutToQuit.connect(hotkey.unregister)
    app.aboutToQuit.connect(watcher.stop)
    app.aboutToQuit.connect(lambda: save_config(win.cfg))
    hard_exit(app.exec())               # 設定已在 aboutToQuit 存好


if __name__ == "__main__":
    main()
