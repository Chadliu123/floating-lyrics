"""
tools/make_demo.py — 產生 README 用的示範畫面（docs/ 資料夾）

直接使用 main.py 的歌詞視窗與繪圖程式，以「離屏繪製」產生圖片，
所以畫面與實際執行時一致（字型依執行環境而定）。
歌詞是示範用的原創文字，不使用真實歌曲的歌詞，避免著作權問題。

用法：
    pip install pillow
    python tools/make_demo.py

產生：
    docs/demo.gif              卡拉 OK 逐字變色 + 羅馬拼音 + 歌名列（動畫）
    docs/style-default.png     預設樣式（日文歌）
    docs/style-chinese.png     中文歌、米白字 + 粉色變色、較深背景
    docs/style-transparent.png 全透明背景、深色字（自動白色描邊）
    docs/menu.png              右鍵選單
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs"

# 用獨立的設定資料夾，不會動到自己平常使用的設定；詞典下載一次後重複使用
os.environ["APPDATA"] = str(Path(tempfile.gettempdir()) / "floatinglyrics-demo")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from PIL import Image  # noqa: E402
from PySide6.QtCore import QBuffer, QIODevice, QPoint, QRectF  # noqa: E402
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QRadialGradient  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import main  # noqa: E402
import romaji  # noqa: E402
from lyrics import lyrics_from_lrc  # noqa: E402
from media_info import NowPlaying  # noqa: E402

# ---------------------------------------------------------------------------
# 示範用的原創歌詞
# ---------------------------------------------------------------------------
JP_SONG = ("夜明けのうた", "示範歌手")
JP_LRC = """
[00:02.00]夜明けの街に 君の声が響く
[00:06.20]遠い空まで この歌を届けよう
[00:10.40]
[00:12.00]消えない光を 胸に抱いて
"""
ZH_SONG = ("晚風", "示範歌手")
ZH_LRC = """
[00:03.00]晚風吹過 城市的燈火
[00:07.00]把這首歌 輕輕唱給你聽
"""


class FakeWatcher:
    """模擬播放器：由腳本直接控制目前播放秒數"""

    def __init__(self):
        self.song = ("", "")
        self.pos = 0.0

    def get(self):
        return NowPlaying("demo", self.song[0], self.song[1], "", 200, self.pos, True)


def wallpaper(w: int, h: int, light: bool = False) -> QImage:
    """產生一張類似桌布的漸層背景"""
    img = QImage(w, h, QImage.Format_ARGB32)
    p = QPainter(img)
    g = QLinearGradient(0, 0, w, h)
    if light:
        g.setColorAt(0, QColor("#F3EEE6"))
        g.setColorAt(1, QColor("#D9E4EC"))
    else:
        g.setColorAt(0, QColor("#2B5876"))
        g.setColorAt(1, QColor("#4E4376"))
    p.fillRect(0, 0, w, h, g)
    # 注意：Qt 的 8 位數色碼是 #AARRGGBB，這裡直接用 RGBA 數值避免混淆
    for cx, cy, r, rgba in ((0.2, 0.3, 0.5, (255, 255, 255, 34)), (0.85, 0.8, 0.45, (255, 214, 165, 34))):
        rg = QRadialGradient(cx * w, cy * h, r * w)
        rg.setColorAt(0, QColor(*rgba))
        rg.setColorAt(1, QColor(0, 0, 0, 0))
        p.fillRect(0, 0, w, h, rg)
    p.end()
    return img


def capture(win, scale: float, light: bool = False, margin: int = 28) -> QImage:
    """把歌詞視窗畫在桌布上，回傳圖片"""
    w, h = win.width() + 2 * margin, win.height() + 2 * margin
    img = QImage(int(w * scale), int(h * scale), QImage.Format_ARGB32)
    img.setDevicePixelRatio(scale)
    p = QPainter(img)
    p.drawImage(QRectF(0, 0, w, h), wallpaper(img.width(), img.height(), light))
    p.end()
    win.render(img, QPoint(margin, margin))
    return img


def settle(win, ticks: int = 40):
    for _ in range(ticks):
        win.tick()


def load_song(win, song, lrc):
    ly = lyrics_from_lrc(lrc)
    ly.romaji = romaji.romanize_lines([t.split("\n", 1)[0] for _, t in ly.lines])
    win.watcher.song = song
    win.watcher.pos = 0
    win.tick()
    win.on_lyrics_loaded(win.track_key, ly)


def qimage_to_pil(img: QImage) -> Image.Image:
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    from io import BytesIO
    return Image.open(BytesIO(bytes(buf.data()))).convert("RGB")


def main_demo():
    OUT.mkdir(exist_ok=True)
    if not romaji.dictionary_ready():
        print("下載日文詞典（只需一次）…")
        if not romaji.download_dictionary():
            sys.exit("詞典下載失敗，無法產生羅馬拼音示範")

    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    cfg = main.load_config()
    cfg.update({"width": 820, "font_size": 32, "song_info": 1, "romaji": True, "fit_bg": True})
    win = main.LyricsWindow(cfg, FakeWatcher())
    win.loader.request = lambda np: None          # 不連網路，直接餵示範歌詞
    win._apply_geometry()

    # ---- 動畫：卡拉 OK + 羅馬拼音 + 歌名列
    load_song(win, JP_SONG, JP_LRC)
    start = time.monotonic()
    frames = []
    t = 1.6
    while t <= 10.2:
        win.watcher.pos = t
        win._info_since = start - (t - 1.0)          # 歌名列依「播放秒數」計時，讓動畫可重現
        if t - 1.0 > main.SONG_INFO_SECONDS:
            win._info_since = start - 99
        settle(win, 6)
        frames.append(qimage_to_pil(capture(win, 1.0)))
        t += 0.2
    # 所有影格共用同一個調色盤：沒變化的區域每格完全相同，GIF 才壓得小
    # 調色盤從多個影格一起取樣，確保白字、變色、桌布的顏色都分得開
    samples = frames[::6]
    sheet = Image.new("RGB", (frames[0].width, frames[0].height * len(samples)))
    for i, f in enumerate(samples):
        sheet.paste(f, (0, i * f.height))
    palette = sheet.quantize(colors=200, method=Image.Quantize.MEDIANCUT)
    pal = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in frames]
    pal[0].save(OUT / "demo.gif", save_all=True, append_images=pal[1:], duration=200, loop=0,
                optimize=True)
    print(f"docs/demo.gif：{len(frames)} 格，{(OUT / 'demo.gif').stat().st_size // 1024} KB")

    # ---- 靜態圖（2 倍解析度）
    def still(name, light=False):
        settle(win)
        capture(win, 2.0, light).save(str(OUT / name))
        print(f"docs/{name}")

    win.watcher.pos = 4.2
    win._info_since = time.monotonic()
    still("style-default.png")

    load_song(win, ZH_SONG, ZH_LRC)
    win.cfg.update({"text_color": "#FFF4D6", "hl_rgb": "#FF7EB9", "bg_level": 2})
    win.watcher.pos = 5.0
    win._info_since = time.monotonic() - 99
    win._update_box_target()
    still("style-chinese.png")

    load_song(win, JP_SONG, JP_LRC)
    win.cfg.update({"text_color": "#1E1E1E", "hl_rgb": "#FF9F5A", "bg_level": 0})
    win.watcher.pos = 8.0
    win._info_since = time.monotonic() - 99
    win._update_box_target()
    still("style-transparent.png", light=True)

    # ---- 右鍵選單
    win.cfg.update({"text_color": "#FFFFFF", "hl_rgb": "#5FD8FF", "bg_level": 1})
    menu = win.build_menu()
    menu.adjustSize()
    pix = menu.grab()
    pix.setDevicePixelRatio(1)
    pix.toImage().save(str(OUT / "menu.png"))
    print("docs/menu.png")


if __name__ == "__main__":
    main_demo()
