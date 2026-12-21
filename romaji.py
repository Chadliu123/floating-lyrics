"""
romaji.py — 日文歌詞轉羅馬拼音

使用 cutlet（底層是 MeCab 日文斷詞 + UniDic 詞典），會依上下文判斷漢字讀音，
例如「君」→ kimi、「人」→ hito、助詞「は」→ wa。
沒有安裝 cutlet 時，本模組會自動停用，不影響其他功能。

UniDic 詞典有 248 MB（壓縮後約 45 MB），為了讓程式本體小一點，不隨程式附帶：
第一次遇到日文歌時，才從 PyPI（Python 官方套件庫）下載 unidic-lite，
並以寫死在程式裡的 SHA-256 驗證檔案沒有被竄改，再解壓到 %APPDATA%\\FloatingLyrics。
（若環境裡已安裝 unidic-lite 套件，例如從原始碼執行，就直接使用它）

單獨執行本檔可測試：  python romaji.py "夢ならばどれほどよかったでしょう"
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import sys
import tarfile
import tempfile
import threading
import time

import requests

from lyrics import USER_AGENT, data_dir

_KANA = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff\uff66-\uff9f]")      # 平假名、片假名
_JP = re.compile(r"[\u3040-\u30ff\u31f0-\u31ff\uff66-\uff9f\u3400-\u9fff]")  # 假名 + 漢字

# 詞典下載來源與驗證資訊（固定版本；換版本時三個值要一起更新）
DICT_VERSION = "1.0.8"
DICT_URL = ("https://files.pythonhosted.org/packages/55/2b/"
            "8cf7514cb57d028abcef625afa847d60ff1ffbf0049c36b78faa7c35046f/unidic-lite-1.0.8.tar.gz")
DICT_SHA256 = "db9d4572d9fdd4d00a97949d4b0741ec480ee05a7e7e2e32f547500dae27b245"
DICT_SIZE_MB = 45
_MAX_DOWNLOAD = 64 * 1024 * 1024            # 超過就中止，避免異常的超大回應塞爆硬碟
_REQUIRED = ("sys.dic", "matrix.bin", "char.bin", "unk.dic", "dicrc", "mecabrc")
_RETRY_AFTER = 600                          # 下載失敗後 10 分鐘內不再重試

_lock = threading.Lock()                    # 保護 cutlet 實例（MeCab Tagger 不保證多執行緒安全）
_dl_lock = threading.Lock()                 # 同一時間只下載一次
_katsu = None                               # cutlet.Cutlet 實例（第一次用到才載入）
_error: str | None = None                   # cutlet 無法載入的原因（永久停用）
_dl_failed_at = 0.0


def available() -> bool:
    """這個版本有沒有羅馬拼音功能（cutlet 能不能載入）"""
    try:
        import cutlet  # noqa: F401
        return True
    except Exception:
        return False


def _dict_root() -> str:
    return os.path.join(data_dir(), f"unidic-lite-{DICT_VERSION}")


def dictionary_path() -> str | None:
    """可用的詞典資料夾；都沒有時回傳 None"""
    try:
        import unidic_lite                         # 已安裝套件（從原始碼執行時）
        if os.path.exists(os.path.join(unidic_lite.DICDIR, "sys.dic")):
            return unidic_lite.DICDIR
    except ImportError:
        pass
    d = os.path.join(_dict_root(), "dicdir")
    if os.path.exists(os.path.join(_dict_root(), ".complete")):
        return d
    return None


def dictionary_ready() -> bool:
    return dictionary_path() is not None


def download_dictionary() -> bool:
    """
    下載並安裝詞典。成功（或本來就有）回傳 True。
    安全措施：只接受 HTTPS、限制大小、比對 SHA-256、解壓時只取 dicdir 內的一般檔案，
    並用 tarfile 的 data 過濾器擋掉路徑穿越與特殊檔案；全部通過才放到正式位置。
    """
    global _dl_failed_at
    with _dl_lock:
        if dictionary_ready():
            return True
        if time.time() - _dl_failed_at < _RETRY_AFTER:
            return False
        tmp = tempfile.mkdtemp(prefix=".dl-", dir=data_dir())
        try:
            tar_path = os.path.join(tmp, "dict.tar.gz")
            h, size = hashlib.sha256(), 0
            with requests.get(DICT_URL, stream=True, timeout=(10, 60),
                              headers={"User-Agent": USER_AGENT}) as r:
                r.raise_for_status()
                with open(tar_path, "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        size += len(chunk)
                        if size > _MAX_DOWNLOAD:
                            raise ValueError("下載檔案大小異常")
                        h.update(chunk)
                        f.write(chunk)
            if h.hexdigest() != DICT_SHA256:
                raise ValueError("詞典檔案的 SHA-256 不符，可能已被竄改，已捨棄")

            prefix = f"unidic-lite-{DICT_VERSION}/unidic_lite/dicdir/"
            out = os.path.join(tmp, "dicdir")
            with tarfile.open(tar_path, "r:gz") as tf:
                members = []
                for m in tf.getmembers():
                    name = m.name[len(prefix):] if m.name.startswith(prefix) else ""
                    if m.isfile() and name and "/" not in name and name not in (".", ".."):
                        m.name = name
                        members.append(m)
                tf.extractall(out, members=members, filter="data")
            missing = [f for f in _REQUIRED if not os.path.exists(os.path.join(out, f))]
            if missing:
                raise ValueError(f"詞典內容不完整：缺少 {missing}")

            root = _dict_root()
            shutil.rmtree(root, ignore_errors=True)       # 清掉上次中斷留下的殘檔
            os.makedirs(root)
            os.replace(out, os.path.join(root, "dicdir"))
            with open(os.path.join(root, ".complete"), "w", encoding="utf-8") as f:
                f.write(DICT_SHA256)
            return True
        except Exception as e:
            _dl_failed_at = time.time()
            print("日文詞典下載失敗：", repr(e))
            return False
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


def _mecab_path(p: str) -> str:
    """
    MeCab 在 Windows 讀不了含中文等非 ASCII 字元的路徑（例如中文使用者名稱），
    盡量換成 8.3 短路徑（C:\\Users\\ABCD~1\\...）。
    """
    if os.name == "nt" and not p.isascii():
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(1024)
            n = ctypes.windll.kernel32.GetShortPathNameW(p, buf, 1024)
            if 0 < n < 1024 and buf.value.isascii():
                return buf.value
        except Exception:  # nosec B110 — 取不到短路徑就沿用原路徑，屬預期的備援
            pass
    return p


def _get():
    global _katsu, _error
    with _lock:
        if _katsu is None and _error is None:
            d = dictionary_path()
            if d is None:
                return None                        # 詞典還沒下載，之後還可以再試
            try:
                import cutlet
                d = _mecab_path(d)
                k = cutlet.Cutlet(mecab_args=f'-r "{os.path.join(d, "mecabrc")}" -d "{d}"')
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
    # cutlet 遇到詞典裡沒有的字（例如日文歌裡夾雜的中文句子）會輸出「?」，這種句子寧可不顯示拼音
    if r.count("?") > text.count("?") + text.count("？"):
        return ""
    r = re.sub(r"\s+([?!,.。、？！])", r"\1", r)   # 標點前面不要空格
    return re.sub(r"\s+", " ", r).strip()


def romanize_lines(lines: list[str]) -> list[str]:
    """整首歌一次轉換；不是日文歌就回傳空清單"""
    if not is_japanese(lines) or _get() is None:
        return []
    return [to_romaji(t) for t in lines]


if __name__ == "__main__":
    if not dictionary_ready():
        print(f"下載日文詞典中（約 {DICT_SIZE_MB} MB）…")
        print("成功" if download_dictionary() else "失敗")
    for s in sys.argv[1:] or ["夢ならばどれほどよかったでしょう", "完璧で嘘つきな君は", "Unhappy? 悩める人の子よ"]:
        print(f"{s} → {to_romaji(s)}")
