"""
手動修正歌詞：「選擇歌詞版本」視窗

自動查到的歌詞不對（別首歌、別的版本、只有純文字）時，
使用者可以自己搜尋 LRCLIB、預覽，挑一份套用到目前這首歌。
選擇會永久記在快取裡（pinned），之後重播不會被自動查詢蓋掉；
按「恢復自動選擇」可以取消。
"""
from __future__ import annotations

import threading

import requests
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QPlainTextEdit, QPushButton, QSplitter,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import romaji
from lyrics import LyricsProvider, clean_artist, clean_title, parse_lrc
from media_info import NowPlaying


def _mmss(sec) -> str:
    sec = int(round(sec or 0))
    return f"{sec // 60}:{sec % 60:02d}"


def first_line_time(result: dict) -> float | None:
    """第一句歌詞的開始時間（比對前奏長短用）"""
    for t, txt in parse_lrc(result.get("syncedLyrics") or ""):
        if txt.strip():
            return t
    return None


def _alt_titles(title: str) -> tuple[str, ...]:
    """片假名歌名再用羅馬拼音搜一次：LRCLIB 上同一首歌常有人用英文名上傳（オリオン → Orion）"""
    if not any("\u30a0" <= c <= "\u30ff" for c in title):
        return ()
    try:
        if romaji.dictionary_ready():
            r = romaji.to_romaji(title)
            return (r,) if r else ()
    except Exception:   # 羅馬拼音只是加分，失敗就算了
        pass
    return ()


def preview_text(result: dict) -> str:
    """預覽用文字：同步歌詞顯示「分:秒  歌詞」，否則顯示純文字"""
    synced = result.get("_lrc") or result.get("syncedLyrics") or ""
    if synced:
        lines = parse_lrc(synced)
        if lines:
            return "\n".join(f"{_mmss(t)}  {txt}".replace("\n", "\n        ") for t, txt in lines)
    return result.get("plainLyrics") or "（沒有歌詞內容）"


class _Bridge(QObject):
    """背景執行緒 → UI 執行緒"""
    done = Signal(int, object, str)     # (搜尋序號, 結果清單, 錯誤訊息)


class LyricsPicker(QDialog):
    FIT_COLS = (3, 4, 5)                # 長度、第一句、歌詞：依內容決定欄寬，其餘欄位平分剩下空間
    CELL_PAD = 48                       # 儲存格左右邊距 + 排序箭頭（Windows 11 外觀邊距較大）

    COLS = ["歌名", "歌手", "專輯", "長度", "第一句", "歌詞"]

    def __init__(self, provider: LyricsProvider, np: NowPlaying, on_change, parent: QWidget | None = None):
        super().__init__(parent)
        self.provider, self.np, self.on_change = provider, np, on_change
        self.results: list[dict] = []
        self._seq = 0
        self._bridge = _Bridge(self)
        self._bridge.done.connect(self._on_results)

        self.setWindowTitle("懸浮歌詞 — 選擇歌詞版本")
        self.setWindowFlags(self.windowFlags() | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.resize(820, 600)
        self.setFont(QFont(["Microsoft JhengHei UI", "Microsoft JhengHei", "Yu Gothic UI",
                            "Noto Sans CJK TC", "sans-serif"], 10))

        lay = QVBoxLayout(self)
        artist = clean_artist(np.artist)
        info = QLabel(f"目前播放：<b>{_esc(np.title)}</b>"
                      + (f" — {_esc(np.artist)}" if np.artist else "")
                      + (f"（{_mmss(np.duration)}）" if np.duration else ""))
        info.setTextFormat(Qt.RichText)
        lay.addWidget(info)
        self.cur_label = QLabel()
        self.cur_label.setStyleSheet("color: gray")
        lay.addWidget(self.cur_label)

        row = QHBoxLayout()
        self.title_edit = QLineEdit(clean_title(np.title, np.artist))
        self.title_edit.setPlaceholderText("歌名")
        self.artist_edit = QLineEdit(artist)
        self.artist_edit.setPlaceholderText("歌手（可留空）")
        self.search_btn = QPushButton("搜尋")
        for w in (self.title_edit, self.artist_edit):
            w.returnPressed.connect(self.search)
        self.search_btn.clicked.connect(self.search)
        row.addWidget(QLabel("歌名"))
        row.addWidget(self.title_edit, 3)
        row.addWidget(QLabel("歌手"))
        row.addWidget(self.artist_edit, 2)
        row.addWidget(self.search_btn)
        lay.addLayout(row)

        self.table = QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        h.setSectionResizeMode(1, QHeaderView.Stretch)
        h.setSectionResizeMode(2, QHeaderView.Stretch)
        for c in self.FIT_COLS:         # 欄寬由 _fit_columns 依文字計算（使用者仍可拖曳調整）
            h.setSectionResizeMode(c, QHeaderView.Interactive)
        self._fit_columns()
        self.table.itemSelectionChanged.connect(self._on_select)
        self.table.cellDoubleClicked.connect(lambda *_: self.apply())

        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText("點選上方任一筆結果，這裡會顯示歌詞預覽")

        split = QSplitter(Qt.Vertical)
        split.addWidget(self.table)
        split.addWidget(self.preview)
        split.setSizes([300, 220])
        lay.addWidget(split, 1)

        self.status = QLabel()
        lay.addWidget(self.status)

        btns = QHBoxLayout()
        self.reset_btn = QPushButton("恢復自動選擇")
        self.reset_btn.setToolTip("取消這首歌的手動選擇，改回程式自動查詢")
        self.reset_btn.clicked.connect(self.reset)
        self.apply_btn = QPushButton("套用")
        self.apply_btn.setDefault(True)
        self.apply_btn.setEnabled(False)
        self.apply_btn.clicked.connect(self.apply)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.close)
        btns.addWidget(self.reset_btn)
        btns.addStretch(1)
        btns.addWidget(self.apply_btn)
        btns.addWidget(cancel)
        lay.addLayout(btns)

        self._refresh_current()
        self.search()

    # ------------------------------------------------------------------
    def _current(self) -> dict | None:
        return self.provider.current_record(self.np.title, self.np.artist, self.np.duration)

    def _refresh_current(self):
        rec = self._current()
        if rec and rec.get("pinned"):
            txt = f"目前使用：手動選擇的版本（{rec.get('match', '')}）"
        elif rec and rec.get("via") not in (None, "notfound"):
            kind = "同步歌詞" if rec.get("synced") else "純文字"
            txt = f"目前使用：自動選擇的{kind}（{rec.get('match', '')}）"
        else:
            txt = "目前使用：沒有找到歌詞"
        self.cur_label.setText(txt)
        self.reset_btn.setEnabled(bool(rec and rec.get("pinned")))

    def _fit_columns(self):
        """
        自己依文字寬度設定欄寬。Qt 的「依內容調整」沒算到 Windows 11 外觀的儲存格邊距，
        文字會被截成「4:06（-17…」「…」。
        """
        cell_fm = self.table.fontMetrics()
        head_fm = self.table.horizontalHeader().fontMetrics()
        for c in self.FIT_COLS:
            w = head_fm.horizontalAdvance(self.COLS[c])
            for r in range(self.table.rowCount()):
                it = self.table.item(r, c)
                if it is not None:
                    w = max(w, cell_fm.horizontalAdvance(it.text()))
            self.table.setColumnWidth(c, w + self.CELL_PAD)

    def search(self):
        title, artist = self.title_edit.text().strip(), self.artist_edit.text().strip()
        if not title and not artist:
            self.status.setText("請輸入歌名或歌手")
            return
        self._seq += 1
        seq = self._seq
        self.status.setText("搜尋中…")
        self.search_btn.setEnabled(False)
        bridge, provider, dur = self._bridge, self.provider, self.np.duration

        def work():
            try:
                res, err = provider.search(title, artist, dur, _alt_titles(title)), ""
            except (requests.RequestException, ValueError) as e:
                res, err = [], f"查詢失敗：{e.__class__.__name__}，請檢查網路後再試"
            try:
                bridge.done.emit(seq, res, err)
            except RuntimeError:        # 視窗已經關掉了
                pass
        threading.Thread(target=work, daemon=True).start()

    def _on_results(self, seq: int, results: list, err: str):
        if seq != self._seq:            # 只顯示最後一次搜尋的結果
            return
        self.search_btn.setEnabled(True)
        self.results = results
        self.preview.clear()
        self.apply_btn.setEnabled(False)
        self.table.setRowCount(len(results))
        cur = self._current() or {}
        cur_id = cur.get("id")
        dur = round(self.np.duration or 0)
        select_row = -1
        for r, x in enumerate(results):
            d = x.get("duration") or 0
            length = _mmss(d)
            if dur and d:
                diff = round(d - dur)
                length += "（相同）" if diff == 0 else f"（{diff:+d} 秒）"
            kind = "逐字同步" if x.get("_word") else "同步" if x.get("syncedLyrics") else "純文字"
            ft = first_line_time(x)
            first = f"{ft:.1f} 秒" if ft is not None else ""
            name = str(x.get("trackName") or "")
            if cur_id is not None and x.get("id") == cur_id:
                name = "✔ " + name      # 目前正在用的這份
                select_row = r
            album = str(x.get("albumName") or "")
            album = "" if album.lower() in ("null", "none", "-") else album
            cells = [name, str(x.get("artistName") or ""), album, length, first, kind]
            for c, text in enumerate(cells):
                it = QTableWidgetItem(text)
                it.setToolTip(text)
                if c == 5 and not x.get("syncedLyrics"):
                    it.setForeground(Qt.gray)
                if c == 3 and dur and d and abs(d - dur) > 15:
                    it.setForeground(Qt.gray)   # 長度差很多，多半是別的版本
                self.table.setItem(r, c, it)
        self._fit_columns()
        # 只比較長度接近（±3 秒）的版本：同一份音源，前奏卻不同，才值得提醒
        near = [x for x in results if not dur or abs((x.get("duration") or 0) - dur) <= 3]
        firsts = [t for t in (first_line_time(x) for x in near) if t is not None]
        spread = (max(firsts) - min(firsts)) if firsts else 0
        if err:
            self.status.setText(err)
        elif not results:
            self.status.setText("沒有找到結果，試試只輸入歌名，或改用原文 / 英文名稱")
        else:
            msg = (f"找到 {len(results)} 筆。同步歌詞、長度接近的排在前面；"
                   "✔ 是目前使用的版本。雙擊或按「套用」即可換上。")
            if spread >= 2:
                msg += (f"\n注意：各版本第一句的時間不同（{min(firsts):.1f}～{max(firsts):.1f} 秒），"
                        "請挑和你聽到的前奏長度對得上的那份。")
            self.status.setText(msg)
        if select_row >= 0:
            self.table.selectRow(select_row)

    def _selected(self) -> dict | None:
        rows = self.table.selectionModel().selectedRows()
        if not rows or rows[0].row() >= len(self.results):
            return None
        return self.results[rows[0].row()]

    def _on_select(self):
        x = self._selected()
        self.apply_btn.setEnabled(x is not None)
        self.preview.setPlainText(preview_text(x) if x else "")

    def apply(self):
        x = self._selected()
        if x is None:
            return
        try:
            self.provider.pin(self.np.title, self.np.artist, self.np.duration, x)
        except OSError as e:
            self.status.setText(f"儲存失敗：{e}")
            return
        self.on_change(f"已套用：{x.get('trackName')} / {x.get('artistName')}")
        self.close()

    def reset(self):
        try:
            self.provider.unpin(self.np.title, self.np.artist, self.np.duration)
        except OSError as e:
            self.status.setText(f"儲存失敗：{e}")
            return
        self.on_change("已恢復自動選擇，重新查詢歌詞中…")
        self.close()


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
