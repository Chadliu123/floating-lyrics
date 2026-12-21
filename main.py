"""
main.py — 懸浮動態歌詞主程式（PySide6）

執行：python main.py
"""

from __future__ import annotations

import json
import os
import sys
import threading

from PySide6.QtCore import QObject, QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QAction, QColor, QFont, QFontMetricsF, QIcon, QPainter,
                           QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

import romaji
from lyrics import Lyrics, LyricsProvider, app_dir, data_dir
from media_info import MediaWatcher, NowPlaying

CONFIG_PATH = os.path.join(data_dir(), "config.json")
DEFAULT_CONFIG = {
    "x": None, "y": None,          # 視窗位置（None = 螢幕下方置中）
    "width": 900,                  # 視窗寬度
    "font_size": 30,               # 目前這句的字級（下一句自動取 0.6 倍）
    "bg_level": 1,                 # 背景深淺等級，對應 BG_ALPHAS
    "offset": 0.0,                 # 時間偏移（秒），正值 = 歌詞提早出現
    "locked": False,               # 鎖定 = 滑鼠穿透
    "karaoke": True,               # 卡拉 OK 逐字變色
    "hl_color": 0,                 # 變色顏色，對應 HL_COLORS
    "romaji": True,                # 日文歌詞加註羅馬拼音
}
BG_ALPHAS = [1, 90, 160, 220]      # 0 級用 alpha=1：肉眼看不見，但仍可以被滑鼠點到拖曳
BG_NAMES = ["全透明", "淡", "中", "深"]
HL_COLORS = [("青", "#5FD8FF"), ("粉", "#FF7EB9"), ("金", "#FFD25E"), ("綠", "#7CF0A0")]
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
        return cfg
    for k, default in DEFAULT_CONFIG.items():
        v = data.get(k)
        if k in ("x", "y"):
            ok = v is None or (isinstance(v, int) and not isinstance(v, bool))
        elif isinstance(default, bool):
            ok = isinstance(v, bool)
        elif isinstance(default, int):
            ok = isinstance(v, int) and not isinstance(v, bool)
        else:
            ok = isinstance(v, (int, float)) and not isinstance(v, bool)
        if k in data and ok:
            cfg[k] = v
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


class LyricsLoader(QObject):
    """在背景執行緒查歌詞，查完用 Qt signal 送回 UI 執行緒"""
    loaded = Signal(str, object)    # (歌曲 key, Lyrics)

    def __init__(self):
        super().__init__()
        self.provider = LyricsProvider()

    def request(self, np: NowPlaying):
        def work():
            try:
                ly = self.provider.get(np.title, np.artist, np.album, np.duration)
            except Exception as e:     # 任何意外都不能讓程式掛掉
                print("取得歌詞失敗：", e)
                ly = Lyrics(source="error")
            try:
                # 日文歌：整首一次轉好羅馬拼音（只轉主歌詞，不含附帶的翻譯行）
                ly.romaji = romaji.romanize_lines([txt.split("\n", 1)[0] for _, txt in ly.lines])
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
        self.loader = LyricsLoader()
        self.loader.loaded.connect(self.on_lyrics_loaded)

        self.track_key = ""
        self.lyrics: Lyrics | None = None
        self.cur_text, self.next_text = "", ""
        self.roma_text = ""            # 目前這句的羅馬拼音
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

    def _rows(self, with_romaji: bool) -> list[tuple[float, float]]:
        """每一列的 (字級, 列高)：大字、[羅馬拼音]、下一句"""
        fs = self.cfg["font_size"]
        rows = [(fs, fs * 1.5)]
        if with_romaji and self.cfg["romaji"]:
            rows.append((fs * 0.55, fs * 0.55 * 1.45))
        rows.append((fs * 0.6, fs * 0.6 * 1.5))
        return rows

    def _apply_geometry(self):
        h = int(sum(hh for _, hh in self._rows(True)) + 16)
        self.resize(self.cfg["width"], h)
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

        if np is not None and np.key != self.track_key:
            # 換歌 → 重新抓歌詞
            self.track_key = np.key
            self.lyrics = None
            self.loader.request(np)

        if np is None:
            cur, roma, nxt, sung = "", "", "", None
            self.target_opacity = 0.0             # 沒有媒體 → 淡出
        else:
            cur, roma, nxt, sung = self.compute_lines(np)
            self.target_opacity = 1.0 if np.playing else 0.45   # 暫停 → 變淡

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
        if (cur, roma, nxt) != (self.cur_text, self.roma_text, self.next_text) or moved:
            self.cur_text, self.roma_text, self.next_text, self.sung = cur, roma, nxt, sung
            self.update()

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
        t = np.position + self.cfg["offset"]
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
            latin = [x for x in subs if romaji.is_romaji(x)]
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
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(15, 15, 20, alpha))
        p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 14, 14)

        pad = 20
        w = r.width() - 2 * pad
        rows = self._rows(bool(self.roma_text))
        y = (r.height() - sum(hh for _, hh in rows)) / 2      # 整組垂直置中
        hl = QColor(HL_COLORS[self.cfg["hl_color"] % len(HL_COLORS)][1])
        texts = [self.cur_text or ""] + ([self.roma_text] if len(rows) == 3 else []) + [self.next_text or ""]
        for n, ((size, hh), text) in enumerate(zip(rows, texts)):
            box = QRectF(pad, y, w, hh)
            if n == 0:                                   # 目前這句：大字、卡拉 OK 變色
                self._draw_text(p, text, box, size, True, QColor(255, 255, 255), sung=self.sung, hl=hl)
            elif len(rows) == 3 and n == 1:              # 羅馬拼音：依大字的進度等比例變色
                sung = None
                if self.sung is not None and self.cur_text:
                    sung = len(text) * min(1.0, self.sung / len(self.cur_text))
                self._draw_text(p, text, box, size, False, QColor(255, 255, 255, 215), sung=sung, hl=hl)
            else:                                        # 下一句 / 翻譯：小字、淡色
                self._draw_text(p, text, box, size, False, QColor(255, 255, 255, 150))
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
        p.setPen(QPen(QColor(0, 0, 0, min(200, color.alpha())), max(2.0, size / 9),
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
        if e.button() == Qt.LeftButton:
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

        act(f"字體放大（目前 {c['font_size']}）", lambda: self.change_font(+2))
        act("字體縮小", lambda: self.change_font(-2))
        act(f"背景：{BG_NAMES[c['bg_level'] % len(BG_NAMES)]}（點擊切換）", self.cycle_bg)
        act("卡拉 OK 逐字變色", lambda on: self.set_cfg("karaoke", bool(on)), checked=c["karaoke"])
        act(f"變色顏色：{HL_COLORS[c['hl_color'] % len(HL_COLORS)][0]}（點擊切換）",
            lambda: self.set_cfg("hl_color", (c["hl_color"] + 1) % len(HL_COLORS)))
        act("日文加註羅馬拼音" + ("" if romaji.available() else "（無法使用）"),
            self.toggle_romaji, checked=c["romaji"])
        m.addSeparator()
        act(f"歌詞提早 0.5 秒（偏移 {c['offset']:+.1f}s）", lambda: self.change_offset(+0.5))
        act("歌詞延後 0.5 秒", lambda: self.change_offset(-0.5))
        act("偏移歸零", lambda: self.change_offset(None))
        m.addSeparator()
        act("鎖定位置（滑鼠穿透）", lambda on: self._apply_lock(on), checked=c["locked"])
        act("重新抓取歌詞", self.refetch)
        act("開啟設定資料夾", lambda: os.startfile(data_dir()) if hasattr(os, "startfile") else None)
        m.addSeparator()
        act("結束", QApplication.quit)
        return m

    def change_font(self, d: int):
        self.cfg["font_size"] = max(12, min(96, self.cfg["font_size"] + d))
        self.cfg["x"], self.cfg["y"] = self.x(), self.y()
        self._apply_geometry()
        save_config(self.cfg)
        self.update()

    def toggle_romaji(self, on):
        self.cfg["romaji"] = bool(on)
        self.cfg["x"], self.cfg["y"] = self.x(), self.y()
        self._apply_geometry()         # 拼音列會改變視窗高度
        self.set_cfg("romaji", bool(on))

    def set_cfg(self, key: str, value):
        self.cfg[key] = value
        save_config(self.cfg)
        self.sung = -1.0               # 強制下一格重畫
        self.update()

    def cycle_bg(self):
        self.cfg["bg_level"] = (self.cfg["bg_level"] + 1) % len(BG_ALPHAS)
        save_config(self.cfg)
        self.update()

    def change_offset(self, d):
        self.cfg["offset"] = 0.0 if d is None else round(self.cfg["offset"] + d, 1)
        save_config(self.cfg)
        self.tray.showMessage("懸浮歌詞", f"時間偏移 {self.cfg['offset']:+.1f} 秒",
                              QSystemTrayIcon.Information, 1200)

    def refetch(self):
        """刪掉這首歌的快取並重查"""
        np = self.watcher.get()
        if np is None:
            return
        key = self.loader.provider.cache_key(np.title, np.artist, np.duration)
        self.loader.provider._cache.pop(key, None)
        self.track_key = ""

    def _apply_lock(self, locked: bool, show: bool = True):
        """鎖定時整個視窗讓滑鼠穿透；要解鎖請用系統匣圖示的選單"""
        self.cfg["locked"] = bool(locked)
        self.setWindowFlag(Qt.WindowTransparentForInput, self.cfg["locked"])
        if show and self.opacity > 0:
            self.show()                # 改 window flag 後 Qt 會把視窗藏起來，要重新 show
        save_config(self.cfg)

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
        self.tray.setToolTip("懸浮歌詞（右鍵開選單）")
        # 每次打開都重建選單，讓勾選狀態、數值保持最新
        self._tray_menu = QMenu()
        self._tray_menu.aboutToShow.connect(self._refresh_tray_menu)
        self.tray.setContextMenu(self._tray_menu)
        self.tray.show()

    def _refresh_tray_menu(self):
        self._tray_menu.clear()
        self.build_menu(self._tray_menu)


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
        lines.append(f"Qt OK, fonts={win.font_for(20, False).families()}")
    except Exception as e:
        ok = False
        lines.append(f"Qt FAIL: {e!r}")
    r = romaji.to_romaji("君の名は")
    if r.startswith("kimi"):
        lines.append(f"Romaji OK: 君の名は → {r}")
    else:
        ok = False
        lines.append(f"Romaji FAIL: {r!r} ({romaji._error})")
    lines.append("RESULT: " + ("PASS" if ok else "FAIL"))
    with open(os.path.join(app_dir(), "selftest.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return 0 if ok else 1


def main():
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    # 高 DPI 下字型邊緣比較銳利
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)    # 視窗隱藏時不要自動結束

    try:
        _migrate_old_files()
    except OSError as e:
        print("舊設定搬移失敗：", e)
    watcher = MediaWatcher()
    watcher.start()
    win = LyricsWindow(load_config(), watcher)
    app.aboutToQuit.connect(watcher.stop)
    app.aboutToQuit.connect(lambda: save_config(win.cfg))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
