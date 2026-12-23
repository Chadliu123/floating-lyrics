"""
「設定」視窗：把原本塞在右鍵選單裡的外觀、顯示、時間、一般設定分頁整理。
所有變更立即生效（直接呼叫歌詞視窗的設定方法），不用按「套用」。
"""
from __future__ import annotations

import os
import sys
import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QDoubleSpinBox,
                               QFormLayout, QHBoxLayout, QLabel, QMenu, QPushButton, QSpinBox,
                               QTabWidget, QVBoxLayout, QWidget)

import autostart
import romaji


def _swatch(hexv: str, size: int = 14) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(QColor(hexv))
    return QIcon(pm)


class ColorButton(QPushButton):
    """顯示目前顏色的按鈕；按下去選預設色或「自訂…」"""

    def __init__(self, title: str, presets, value: str, on_change):
        super().__init__()
        self.title, self.presets, self.on_change = title, presets, on_change
        self.set_value(value)
        menu = QMenu(self)
        for name, hexv in presets:
            menu.addAction(_swatch(hexv), name).triggered.connect(
                lambda _=False, v=hexv: self._pick(v))
        menu.addSeparator()
        menu.addAction("自訂…").triggered.connect(self._custom)
        self.setMenu(menu)

    def set_value(self, hexv: str):
        self.value = hexv.upper()
        names = {h.upper(): n for n, h in self.presets}
        self.setIcon(_swatch(self.value, 16))
        self.setText(f" {names.get(self.value, '自訂')}  {self.value}")

    def _pick(self, hexv: str):
        self.set_value(hexv)
        self.on_change(self.value)

    def _custom(self):
        c = QColorDialog.getColor(QColor(self.value), self.window(), f"懸浮歌詞 — {self.title}")
        if c.isValid():
            self._pick(c.name().upper())


class SettingsDialog(QDialog):
    def __init__(self, win, parent: QWidget | None = None):
        """win：LyricsWindow（設定都透過它的方法套用，避免兩邊邏輯不一致）"""
        super().__init__(parent)
        # 常數（顏色清單等）取自歌詞視窗所在的模組：直接執行 main.py 時它叫 __main__，
        # 用 import main 會載入第二份，所以不這樣做
        m = sys.modules[type(win).__module__]
        self.win, self.m = win, m
        c = win.cfg
        self.setWindowTitle("懸浮歌詞 — 設定")
        self.setWindowFlags(self.windowFlags() | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMinimumWidth(460)

        tabs = QTabWidget()
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)

        # ---------------- 外觀 ----------------
        f = self._tab(tabs, "外觀")
        self.font_size = QSpinBox(minimum=12, maximum=96, singleStep=2, suffix=" pt")
        self.font_size.setValue(c["font_size"])
        self.font_size.valueChanged.connect(win.set_font_size)
        f.addRow("字體大小", self.font_size)
        self.width_box = QSpinBox(minimum=300, maximum=4000, singleStep=50, suffix=" px")
        self.width_box.setValue(c["width"])
        self.width_box.setKeyboardTracking(False)       # 打完數字才套用，不要每個字都跳一次
        self.width_box.valueChanged.connect(win.set_width)
        f.addRow("視窗寬度", self.width_box)
        self.bg = QComboBox()
        self.bg.addItems(m.BG_NAMES)
        self.bg.setCurrentIndex(c["bg_level"])
        self.bg.currentIndexChanged.connect(win.set_bg_level)
        f.addRow("背景", self.bg)
        self.fit_bg = self._check("背景貼合文字寬度", c["fit_bg"], lambda on: win.set_cfg("fit_bg", on))
        f.addRow("", self.fit_bg)
        self.text_color = ColorButton("文字顏色", m.TEXT_COLORS, c["text_color"],
                                      lambda v: win.set_cfg("text_color", v))
        f.addRow("文字顏色", self.text_color)
        self.hl_color = ColorButton("變色顏色", m.HL_COLORS, c["hl_rgb"], lambda v: win.set_cfg("hl_rgb", v))
        f.addRow("卡拉 OK 變色顏色", self.hl_color)
        reset = QPushButton("外觀恢復預設值")
        reset.clicked.connect(self.reset_look)
        f.addRow("", reset)

        # ---------------- 顯示 ----------------
        f = self._tab(tabs, "顯示")
        self.karaoke = self._check("卡拉 OK 逐字變色", c["karaoke"], lambda on: win.set_cfg("karaoke", on))
        f.addRow(self.karaoke)
        self.song_info = QComboBox()
        self.song_info.addItems(m.SONG_INFO_MODES)
        self.song_info.setCurrentIndex(c["song_info"])
        self.song_info.currentIndexChanged.connect(win.set_song_info)
        f.addRow("顯示歌名", self.song_info)
        note = ("（無法使用）" if not romaji.available() else "" if romaji.dictionary_ready()
                else f"（日文首次需下載約 {romaji.DICT_SIZE_MB} MB 詞典）")
        self.romaji = self._check("日文、韓文歌詞加註羅馬拼音" + note, c["romaji"], win.toggle_romaji)
        f.addRow(self.romaji)
        self.hide_fs = self._check("其他程式全螢幕時自動隱藏（遊戲、影片、簡報）", c["hide_fullscreen"],
                                   lambda on: win.set_cfg("hide_fullscreen", on))
        f.addRow(self.hide_fs)

        # ---------------- 時間 ----------------
        f = self._tab(tabs, "時間")
        self.global_offset = self._offset_box(c["offset"])
        self.global_offset.valueChanged.connect(win.set_global_offset)
        f.addRow("所有歌曲的基準偏移", self.global_offset)
        np = win.watcher.get()
        self.song_label = QLabel()
        self.song_label.setWordWrap(True)
        f.addRow("目前歌曲", self.song_label)
        self.song_offset = self._offset_box(win.song_offset())
        self.song_offset.valueChanged.connect(win.set_song_offset)
        f.addRow("這首歌的偏移", self.song_offset)
        self._show_song(np)
        tip = QLabel("正值 = 歌詞提早出現。實際偏移 = 基準 + 這首歌。\n"
                     "「這首歌的偏移」會永久記住，下次播放同一首歌自動套用；\n"
                     "右鍵選單的「提早 / 延後 0.5 秒」調整的也是這首歌的偏移。")
        tip.setStyleSheet("color: gray")
        f.addRow(tip)

        # ---------------- 一般 ----------------
        f = self._tab(tabs, "一般")
        self.autostart = self._check("開機自動啟動", autostart.is_enabled(), win.toggle_autostart)
        self.autostart.setEnabled(autostart.supported())
        f.addRow(self.autostart)
        self.auto_update = self._check("自動檢查更新（每天最多一次；有新版只跳通知，不會自動下載）",
                                       c["auto_update"], lambda on: win.set_cfg("auto_update", on))
        f.addRow(self.auto_update)
        last = c.get("last_update_check") or 0
        self.last_check = QLabel("　上次自動檢查：" + (time.strftime("%Y-%m-%d %H:%M", time.localtime(last))
                                                 if last else "還沒有檢查過"))
        self.last_check.setStyleSheet("color: gray")
        f.addRow(self.last_check)
        self.locked = self._check("鎖定位置（滑鼠穿透，Ctrl+Alt+L 切換）", c["locked"],
                                  lambda on: win._apply_lock(on))
        f.addRow(self.locked)
        row = QHBoxLayout()
        for text, path in (("開啟設定資料夾", m.data_dir), ("開啟記錄檔", m.applog.log_path)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, p=path: self._open(p()))
            row.addWidget(b)
        row.addStretch(1)
        f.addRow(row)
        info = QLabel(f"設定與記錄檔位置：{m.data_dir()}")
        info.setStyleSheet("color: gray")
        info.setWordWrap(True)
        info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        f.addRow(info)

        close = QPushButton("關閉")
        close.setDefault(True)
        close.clicked.connect(self.close)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(close)
        lay.addLayout(bottom)

    # ------------------------------------------------------------------
    @staticmethod
    def _tab(tabs: QTabWidget, name: str) -> QFormLayout:
        page = QWidget()
        form = QFormLayout(page)
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        tabs.addTab(page, name)
        return form

    @staticmethod
    def _check(text: str, checked: bool, fn) -> QCheckBox:
        cb = QCheckBox(text)
        cb.setChecked(bool(checked))
        cb.toggled.connect(lambda on: fn(bool(on)))
        return cb

    @staticmethod
    def _offset_box(value: float) -> QDoubleSpinBox:
        box = QDoubleSpinBox(minimum=-30.0, maximum=30.0, singleStep=0.5, decimals=1, suffix=" 秒")
        box.setValue(value)
        box.setKeyboardTracking(False)
        return box

    def _open(self, path: str):
        if not os.path.exists(path):
            self.win.notify("記錄檔還沒有內容")
            return
        if hasattr(os, "startfile"):
            # 只開啟程式自己固定的設定資料夾 / 記錄檔，不含任何外部輸入
            os.startfile(path)  # nosec B606

    def reset_look(self):
        d = self.m.DEFAULT_CONFIG
        self.font_size.setValue(d["font_size"])
        self.width_box.setValue(d["width"])
        self.bg.setCurrentIndex(d["bg_level"])
        self.fit_bg.setChecked(d["fit_bg"])
        self.text_color._pick(d["text_color"])
        self.hl_color._pick(self.m.HL_COLORS[0][1])

    def _show_song(self, np):
        self.song_label.setText(f"♪ {np.title}" + (f" — {np.artist}" if np.artist else "")
                                if np else "（目前沒有播放中的歌曲）")
        self.song_offset.setEnabled(np is not None)

    def sync(self):
        """從外部改了設定（例如快捷鍵鎖定、右鍵調偏移、換歌）時，更新視窗上的值"""
        self._show_song(self.win.watcher.get())
        for w, v in ((self.locked, self.win.cfg["locked"]),):
            w.blockSignals(True)
            w.setChecked(v)
            w.blockSignals(False)
        for box, v in ((self.song_offset, self.win.song_offset()),
                       (self.global_offset, self.win.cfg["offset"])):
            box.blockSignals(True)
            box.setValue(v)
            box.blockSignals(False)
