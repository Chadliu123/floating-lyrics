"""
每首歌各自的時間偏移

同一首歌在不同音源（MV、專輯版）前奏長短不一，偏移量必須跟著歌走，不能全部共用。
存在 %APPDATA%\\FloatingLyrics\\song_offsets.json，key 和歌詞快取相同（歌名|歌手|長度）。
實際偏移 = 設定裡「所有歌曲的基準偏移」+ 這首歌的偏移。
"""
from __future__ import annotations

import json
import os
import threading

from lyrics import LyricsProvider, data_dir

LIMIT = 30.0            # 單首歌偏移上限（秒）
MAX_ENTRIES = 5000      # 最多記幾首歌，超過就刪掉最早記的


class SongOffsets:
    def __init__(self, path: str | None = None):
        self.path = path or os.path.join(data_dir(), "song_offsets.json")
        self._lock = threading.Lock()
        try:
            with open(self.path, encoding="utf-8") as f:
                raw = json.load(f)
        except (OSError, ValueError):
            raw = {}
        # 檔案可能毀損或被改過：只保留格式正確、範圍合理的值
        self._data: dict[str, float] = {
            k: round(float(v), 1) for k, v in (raw.items() if isinstance(raw, dict) else [])
            if isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool)
            and abs(v) <= LIMIT and v != 0}

    @staticmethod
    def key(title: str, artist: str, duration: float) -> str:
        return LyricsProvider.cache_key(title, artist, duration)

    def get(self, title: str, artist: str, duration: float) -> float:
        with self._lock:
            return self._data.get(self.key(title, artist, duration), 0.0)

    def set(self, title: str, artist: str, duration: float, value: float) -> float:
        """設定這首歌的偏移（0 = 刪除紀錄），回傳實際存下的值"""
        value = round(max(-LIMIT, min(LIMIT, float(value))), 1)
        k = self.key(title, artist, duration)
        with self._lock:
            self._data.pop(k, None)            # 先刪再加：最近調整的排在最後，淘汰時保留
            if value:
                self._data[k] = value
            while len(self._data) > MAX_ENTRIES:
                self._data.pop(next(iter(self._data)))
            self._save()
        return value

    def __len__(self):
        return len(self._data)

    def _save(self):
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False)
            os.replace(tmp, self.path)
        except OSError as e:
            print("歌曲偏移存檔失敗：", e)
