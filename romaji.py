"""
romaji.py — 日文歌詞轉羅馬拼音

使用 cutlet（底層是 MeCab 日文斷詞 + UniDic 詞典），會依上下文判斷漢字讀音，
例如「君」→ kimi、「人」→ hito、助詞「は」→ wa。
沒有安裝 cutlet 時，本模組會自動停用，不影響其他功能。

單獨執行本檔可測試：  python romaji.py "夢ならばどれほどよかったでしょう"
"""

from __future__ import annotations

import re
import sys
import threading

_KANA = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff\uff66-\uff9f]")      # 平假名、片假名
_JP = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff\uff66-\uff9f\u3400-\u9fff]")  # 假名 + 漢字

_lock = threading.Lock()
_katsu = None          # cutlet.Cutlet 實例（第一次用到才載入）
_error: str | None = None


def available() -> bool:
    return _get() is not None


def _get():
    global _katsu, _error
    with _lock:
        if _katsu is None and _error is None:
            try:
                import cutlet
                k = cutlet.Cutlet()
                k.use_foreign_spelling = False   # 外來語照讀音拼（メディア → media），不換成英文原字
                _katsu = k
            except Exception as e:               # 沒安裝、或詞典載入失敗
                _error = repr(e)
                print("羅馬拼音功能停用：", _error)
        return _katsu


def is_japanese(lines: list[str]) -> bool:
    """
    判斷整首歌是不是日文：有假名的句子夠多才算。
    只看「有沒有漢字」會把中文歌誤判，所以一定要有假名。
    """
    texts = [t for t in lines if t.strip()]
    if not texts:
        return False
    kana_lines = sum(1 for t in texts if _KANA.search(t))
    return kana_lines >= 3 or kana_lines >= len(texts) * 0.2


def is_latin(text: str) -> bool:
    """這行是不是拉丁字母寫的（例如歌詞檔裡本來就附的羅馬拼音）"""
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c.isascii() for c in letters) / len(letters) > 0.9


# 一個日文音節的羅馬拼音：(子音)(y)母音、n、或促音的重複子音（kk、tt…）
_SYL = r"(?:(?:ch|sh|ts|[kgsztdnhbpmyrwfjv])y?)?[aiueoāīūēōâîûêô]|n'?|[kstpgbdcmj](?=[kstpgbdcmj])"
_ROMAJI_WORD = re.compile(rf"(?:{_SYL})+")


def is_romaji(text: str) -> bool:
    """
    這行是不是日文的羅馬拼音（而不是英文翻譯）。
    看每個單字能不能完全拆成日文音節，夠多單字符合才算。
    """
    if not is_latin(text):
        return False
    words = re.findall(r"[a-zāīūēōâîûêô']+", text.lower())
    if not words:
        return False
    ok = sum(1 for w in words if _ROMAJI_WORD.fullmatch(w.replace("'", "")))
    return ok / len(words) >= 0.75


def to_romaji(text: str) -> str:
    """把一句日文轉成羅馬拼音；不含日文的句子（例如整句英文）回傳空字串"""
    if not text or not _JP.search(text):
        return ""
    k = _get()
    if k is None:
        return ""
    with _lock:                                  # MeCab Tagger 不保證多執行緒安全
        r = k.romaji(text, capitalize=False)
    r = re.sub(r"\s+([?!,.。、？！])", r"\1", r)   # 標點前面不要空格
    return re.sub(r"\s+", " ", r).strip()


def romanize_lines(lines: list[str]) -> list[str]:
    """整首歌一次轉換；不是日文歌就回傳空清單"""
    if not is_japanese(lines) or not available():
        return []
    return [to_romaji(t) for t in lines]


if __name__ == "__main__":
    for s in sys.argv[1:] or ["夢ならばどれほどよかったでしょう", "完璧で嘘つきな君は", "Unhappy? 悩める人の子よ"]:
        print(f"{s} → {to_romaji(s)}")
