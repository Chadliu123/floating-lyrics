"""
記錄檔：%APPDATA%\\FloatingLyrics\\floatinglyrics.log

exe 版沒有主控台，print 的訊息和程式錯誤原本都會無聲消失，出問題時無從查起。
setup() 之後：
  - print 的內容 → 記錄檔（從原始碼執行時，主控台照樣看得到）
  - 沒被攔下的例外（主執行緒、背景執行緒）→ 連同錯誤位置寫進記錄檔
檔案最多約 512 KB，滿了換到 .log.1（只留一份舊的），不會無限長大。
記錄檔只存在本機，不會上傳；內容包含播放的歌名與查詢結果，方便除錯。
"""
from __future__ import annotations

import logging
import logging.handlers
import os
import platform
import sys
import threading

from lyrics import data_dir

MAX_BYTES = 512 * 1024
log = logging.getLogger("FloatingLyrics")


def log_path() -> str:
    return os.path.join(data_dir(), "floatinglyrics.log")


class _Writer:
    """把 print 的輸出一行一行寫進 log；原本有主控台的話也照樣輸出"""

    def __init__(self, level: int, original):
        self.level, self.original = level, original
        self._buf = ""
        self._lock = threading.Lock()

    def write(self, s: str) -> int:
        if self.original is not None:
            try:
                self.original.write(s)
            except (OSError, ValueError, UnicodeError):
                pass
        with self._lock:
            self._buf += s
            *lines, self._buf = self._buf.split("\n")
        for line in lines:
            if line.strip():
                log.log(self.level, line.rstrip())
        return len(s)

    def flush(self):
        if self.original is not None:
            try:
                self.original.flush()
            except (OSError, ValueError):
                pass

    def isatty(self) -> bool:
        return False


def setup(path: str | None = None):
    path = path or log_path()
    handler = logging.handlers.RotatingFileHandler(
        path, maxBytes=MAX_BYTES, backupCount=1, encoding="utf-8", delay=True)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    for h in list(log.handlers):
        log.removeHandler(h)
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False

    if not isinstance(sys.stdout, _Writer):
        sys.stdout = _Writer(logging.INFO, sys.stdout)
        sys.stderr = _Writer(logging.WARNING, sys.stderr)

    def excepthook(tp, value, tb):
        log.error("未處理的錯誤", exc_info=(tp, value, tb))
    sys.excepthook = excepthook

    def thread_hook(args):
        if args.exc_type is not SystemExit:
            log.error(f"背景執行緒 {args.thread.name if args.thread else ''} 發生錯誤",
                      exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
    threading.excepthook = thread_hook

    import build_info
    log.info(f"===== 懸浮歌詞 {build_info.VERSION} 啟動（{platform.platform()}，"
             f"Python {platform.python_version()}）=====")
    return path
