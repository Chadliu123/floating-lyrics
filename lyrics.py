"""
lyrics.py — 從 LRCLIB 取得同步歌詞、解析 LRC、本機快取

流程：
  1. 清理歌名（去掉 (Official Video)、【MV】、feat. ...）
  2. /api/get 精確查詢（歌名 + 歌手 + 專輯 + 長度）
  3. 查不到 → /api/search 模糊搜尋，選長度最接近、且有同步歌詞的結果
  4. 結果（包含「查無歌詞」）存進 lyrics_cache.json

單獨執行本檔可測試：
  python lyrics.py "歌名" "歌手" ["專輯"] [長度秒數]
"""

from __future__ import annotations

import bisect
import json
import os
import re
import sys
import threading
import time
from dataclasses import dataclass, field

import requests

try:                            # LRCLIB 的 lyricsfile 欄位是 YAML（含逐字時間）
    import yaml
    _YamlLoader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
except ImportError:             # 沒裝也能用，只是沒有逐字時間
    yaml = None

API = "https://lrclib.net/api"
USER_AGENT = "FloatingLyrics/0.1 (https://github.com/th-ch/youtube-music companion)"
TIMEOUT = 8                     # 每個 HTTP 請求的逾時秒數
NOT_FOUND_RETRY = 24 * 3600     # 查無歌詞的快取，一天後才再查一次
MAX_RESPONSE = 5 * 1024 * 1024  # LRCLIB 單次回應上限 5 MB（正常一首歌只有幾 KB）
MAX_CACHE_ENTRIES = 3000        # 快取最多保留幾首歌，超過就刪掉最舊的
CACHE_VERSION = 3               # 快取格式版本；舊版的紀錄會在背景重查一次（3：加入逐字時間）
MAX_LYRICSFILE = 512 * 1024     # lyricsfile（YAML）大小上限
# 歌名 / 專輯含這些字的多半是別的版本（Remix、英文版、現場版…），自動挑選時排在後面
_VARIANT = re.compile(r"remix|\blive\b|acoustic|instrumental|\binst\b|off\s*vocal|karaoke|english|"
                      r"tv\s*size|sped\s*up|slowed|nightcore|\bcover\b|ライブ|カラオケ|英語", re.I)


def app_dir() -> str:
    """程式本身所在的資料夾（打包成 exe 時是 exe 所在的資料夾）"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def data_dir() -> str:
    """
    設定檔與快取的專屬資料夾：Windows 為 %APPDATA%\\FloatingLyrics。
    不放在 exe 旁邊，避免和同資料夾裡其他程式的 config.json 撞名而互相覆蓋。
    """
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    d = os.path.join(base, "FloatingLyrics")
    os.makedirs(d, exist_ok=True)
    return d


# ---------------------------------------------------------------------------
# 歌名清理
# ---------------------------------------------------------------------------
# 括號裡出現這些字就整段刪掉
_JUNK_WORDS = (
    r"official|video|audio|lyrics?|lyric video|music video|mv|m/v|pv|hd|hq|4k|"
    r"visualizer|full ver(?:sion)?|remaster(?:ed)?(?: \d{4})?|歌詞|字幕|中字|"
    r"官方|完整版|高音質|feat\.?|ft\.?|with "
)


def clean_title(title: str, artist: str = "") -> str:
    t = title
    # 【MV】、[MV] 這類「全形/方括號」幾乎都是雜訊，直接刪
    t = re.sub(r"【[^】]*】", " ", t)
    t = re.sub(r"\[[^\]]*\]", " ", t)
    # 圓括號：只有內容含雜訊字時才刪（保留像「(Remix)」以外的正常副標也可接受）
    for l, r in [("(", ")"), ("（", "）"), ("〔", "〕")]:
        pat = re.escape(l) + r"([^" + re.escape(l + r) + r"]*)" + re.escape(r)
        t = re.sub(pat, lambda m: " " if re.search(_JUNK_WORDS, m.group(1), re.I) else m.group(0), t)
    # 「歌名 feat. XXX」→「歌名」
    t = re.sub(r"\s+(?:feat\.?|ft\.?|featuring)\s+.*$", "", t, flags=re.I)
    # 「歌手 - 歌名」格式（常見於瀏覽器播 YouTube 影片）
    if " - " in t:
        left, right = t.split(" - ", 1)
        if artist and _norm(artist) and (_norm(artist) in _norm(left) or _norm(left) in _norm(artist)):
            t = right
    # 結尾沒加括號的「Official Music Video」「MV」
    t = re.sub(r"\s*(?:official\s*)?(?:music\s*video|lyric\s*video|video|audio|m/?v)\s*$", "", t, flags=re.I)
    # 「YOASOBI「アイドル」」「米津玄師『Lemon』」→ 去掉歌手只留引號內的歌名
    m = re.search(r"[「『](.+?)[」』]", t)
    if m:
        rest = _norm(t.replace(m.group(0), " "))
        if not rest or (artist and (rest in _norm(artist) or _norm(clean_artist(artist)) in rest)):
            t = m.group(1)
    # 「歌名 | 節目名稱」→ 只留前段
    t = re.split(r"\s[|｜]\s", t, maxsplit=1)[0]
    t = re.sub(r"\s+", " ", t).strip(" -–—_")
    return t or title.strip()


def clean_artist(artist: str) -> str:
    a = re.sub(r"\s*-\s*Topic$", "", artist, flags=re.I)      # YouTube 自動頻道「XXX - Topic」
    a = re.sub(r"(VEVO|Official|官方頻道)$", "", a, flags=re.I)
    # 多位歌手只取第一位，查詢命中率較高
    a = re.split(r"\s*(?:,|、|&| x | X |feat\.?|ft\.?)\s*", a, maxsplit=1)[0]
    return a.strip() or artist.strip()


def _norm(s: str) -> str:
    return re.sub(r"[\s\W_]+", "", s.lower())


# ---------------------------------------------------------------------------
# LRC 解析
# ---------------------------------------------------------------------------
_TS = re.compile(r"\[(\d+):(\d{1,2}(?:[.:]\d{1,3})?)\]")


_WORD_TS = re.compile(r"<(\d+):(\d{1,2}(?:[.:]\d{1,3})?)>")   # 增強型 LRC 的逐字時間 <mm:ss.xx>


def _weight(text: str) -> float:
    """估計一句要唱多久用的「字重」：中日韓文字 1、拉丁字母 0.3、空白與標點 0"""
    w = 0.0
    for ch in text:
        o = ord(ch)
        if 0x3040 <= o <= 0x9FFF or 0xAC00 <= o <= 0xD7AF or 0xF900 <= o <= 0xFAFF:
            w += 1.0
        elif ch.isalnum():
            w += 0.3
    return w


@dataclass
class Lyrics:
    lines: list[tuple[float, str]] = field(default_factory=list)  # [(秒數, 文字)]，已排序
    plain: str = ""          # 只有純文字歌詞時使用
    source: str = ""         # 除錯用：從哪裡找到的
    # 逐字時間（增強型 LRC 才有）：與 lines 一一對應，每行是 [(秒數, 第幾個字開始)]
    marks: list[list[tuple[float, int]]] = field(default_factory=list)
    # 羅馬拼音（日文歌才有）：與 lines 一一對應，空字串表示這句不需要
    romaji: list[str] = field(default_factory=list)

    @property
    def synced(self) -> bool:
        return bool(self.lines)

    def index_at(self, t: float) -> int:
        """回傳時間 t 對應的歌詞行索引；還沒到第一句時回傳 -1"""
        times = [x[0] for x in self.lines]
        return bisect.bisect_right(times, t) - 1

    def line_end(self, i: int) -> float:
        """推算第 i 句「唱完」的時間"""
        start, text = self.lines[i]
        main = text.split("\n", 1)[0]
        gap = (self.lines[i + 1][0] - start) if i + 1 < len(self.lines) else 8.0
        # 依字數估計演唱時間；兩句間隔很長（間奏）時才不會填得太慢
        est = 0.45 * _weight(main) + 1.2
        # 預留一點空檔，讓整句變滿色後停留一下再換句
        return start + max(0.3, min(gap * 0.92, est))

    def sung_chars(self, i: int, t: float) -> float:
        """
        卡拉 OK 進度：第 i 句（主歌詞）在時間 t 已唱到第幾個字（可為小數）。
        有逐字時間就照標記內插，否則依整句時間平均推進。
        """
        if not (0 <= i < len(self.lines)):
            return 0.0
        start, text = self.lines[i]
        n = len(text.split("\n", 1)[0])
        if n == 0 or t <= start:
            return 0.0
        pts = [(start, 0)]
        if i < len(self.marks):
            pts += [(ts, c) for ts, c in self.marks[i] if ts >= start]
        last_t, last_c = pts[-1]
        if last_c < n:                       # 最後一段補上「唱完」的時間點
            pts.append((max(self.line_end(i), last_t + 0.3), n))
        for (t0, c0), (t1, c1) in zip(pts, pts[1:]):
            if t < t1:
                return c0 + (c1 - c0) * (t - t0) / max(1e-6, t1 - t0)
        return float(n)


def _split_words(lyric: str, offset: float) -> tuple[str, list[tuple[float, int]]]:
    """把「<00:01.00>夢<00:01.40>なら」拆成純文字與 [(秒數, 字的位置)]"""
    text, marks, pos = "", [], 0
    for m in _WORD_TS.finditer(lyric):
        text += lyric[pos:m.start()]
        sec = int(m.group(1)) * 60 + float(m.group(2).replace(":", ".")) - offset
        marks.append((max(0.0, sec), len(text)))
        pos = m.end()
    text += lyric[pos:]
    # 去掉前後空白時，標記位置也要跟著平移
    lead = len(text) - len(text.lstrip())
    text = text.strip()
    marks = [(ts, min(len(text), max(0, c - lead))) for ts, c in marks]
    return text, marks


def parse_lrc_full(text: str) -> tuple[list[tuple[float, str]], list[list[tuple[float, int]]]]:
    """解析 LRC，回傳 (每行 [(秒數, 文字)], 每行的逐字時間)"""
    offset = 0.0
    m = re.search(r"\[offset:\s*([+-]?\d+)\]", text, re.I)
    if m:
        offset = int(m.group(1)) / 1000.0   # LRC 的 offset 單位是毫秒，正值代表歌詞提早
    out = []
    for line in text.splitlines():
        stamps = _TS.findall(line)
        if not stamps:
            continue                         # [ar:] [ti:] 之類的資訊標籤略過
        lyric, marks = _split_words(_TS.sub("", line), offset)
        for mm, ss in stamps:
            sec = int(mm) * 60 + float(ss.replace(":", "."))
            out.append((max(0.0, sec - offset), lyric, marks))
    out.sort(key=lambda x: x[0])      # 穩定排序：同時間的行維持原順序
    # 同一個時間戳有多行（例如原文 + 羅馬拼音 / 翻譯）→ 合併成一句，用換行分隔
    # 逐字時間只保留第一行（主歌詞）的
    lines: list[tuple[float, str]] = []
    marks_all: list[list[tuple[float, int]]] = []
    for sec, lyric, marks in out:
        if lines and abs(lines[-1][0] - sec) < 0.01 and lines[-1][1] and lyric:
            lines[-1] = (lines[-1][0], lines[-1][1] + "\n" + lyric)
        else:
            lines.append((sec, lyric))
            marks_all.append(marks)
    return lines, marks_all


def parse_lrc(text: str) -> list[tuple[float, str]]:
    return parse_lrc_full(text)[0]


def lyrics_from_lrc(text: str, plain: str = "", source: str = "") -> Lyrics:
    lines, marks = parse_lrc_full(text)
    return Lyrics(lines=lines, plain=plain, source=source, marks=marks)


# ---------------------------------------------------------------------------
# LRCLIB lyricsfile（YAML）→ 增強型 LRC
# ---------------------------------------------------------------------------
def _fmt_ts(ms: int) -> str:
    cs = max(0, int(round(ms / 10)))
    return f"{cs // 6000:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _lf_lines(lyricsfile) -> list[dict]:
    """解析 lyricsfile，回傳格式正確的行 [{"text","start","end","words":[(ms,文字)]}]；失敗回傳 []"""
    if yaml is None or not isinstance(lyricsfile, str) or not lyricsfile or len(lyricsfile) > MAX_LYRICSFILE:
        return []
    try:
        doc = yaml.load(lyricsfile, Loader=_YamlLoader)  # nosec B506  (_YamlLoader 一定是 SafeLoader)
    except Exception:   # YAML 格式錯誤（yaml.YAMLError 以外也可能丟 ValueError 等）
        return []
    raw = doc.get("lines") if isinstance(doc, dict) else None
    if not isinstance(raw, list) or len(raw) > 2000:
        return []
    out = []
    for ln in raw:
        if not isinstance(ln, dict):
            return []
        text, start, end = ln.get("text"), ln.get("start_ms"), ln.get("end_ms")
        if not isinstance(text, str) or not isinstance(start, int):
            return []
        words = []
        ws = ln.get("words")
        if isinstance(ws, list) and len(ws) <= 500:
            for w in ws:
                if isinstance(w, dict) and isinstance(w.get("text"), str) and isinstance(w.get("start_ms"), int):
                    words.append((w["start_ms"], w["text"]))
            if words and "".join(t for _, t in words).strip() != text.strip():
                words = []          # 逐字拼起來和整句對不上 → 不用逐字
        out.append({"text": text, "start": start, "end": end if isinstance(end, int) and end > start else None,
                    "words": words})
    return out


def enhance_synced(d: dict) -> tuple[str, bool]:
    """
    用 LRCLIB 回傳的 lyricsfile 補強 syncedLyrics：
      - 有逐字時間 → 轉成增強型 LRC（<mm:ss.xx> 逐字標記），卡拉 OK 照每個字變色
      - 只有每句結束時間 → 在句尾加上結束標記，變色進度不必用猜的
    lyricsfile 必須和 syncedLyrics 逐句對得上（文字相同、時間相近）才採用：
    LRCLIB 上偶爾有人把別的版本（例如英文版）的逐字資料混進來。
    回傳 (LRC 文字, 是否有逐字時間)
    """
    synced = d.get("syncedLyrics") or ""
    if not synced:
        return "", False
    lf = _lf_lines(d.get("lyricsfile"))
    if not lf:
        return synced, False
    allx = parse_lrc(synced)
    base = [(t, x) for t, x in allx if x.strip()]
    lfx = [x for x in lf if x["text"].strip()]
    if not base or len(base) != len(lfx):
        return synced, False
    ok = sum(1 for (t, x), f in zip(base, lfx)
             if _norm(x.split("\n", 1)[0]) == _norm(f["text"]) and abs(t - f["start"] / 1000) < 1.0)
    if ok < len(base) * 0.9:
        return synced, False
    out, has_words = [], False
    starts = sorted({g["start"] for g in lf})
    pairs = iter(lfx)
    for t, x in allx:
        if not x.strip():
            out.append(f"[{_fmt_ts(t * 1000)}]")        # 空白行（間奏）照樣保留
            continue
        f = next(pairs)
        main, *subs = x.split("\n")
        ts = _fmt_ts(f["start"])
        if f["words"] and _norm(main) == _norm(f["text"]):
            has_words = True
            body = "".join(f"<{_fmt_ts(ms)}>{w}" for ms, w in f["words"])
        else:
            body = main
        # 句尾時間：很多上傳者的 end 只是「下一句開始」自動填的，那不是真的唱完時間，不採用
        k = bisect.bisect_right(starts, f["start"])
        nxt = starts[k] if k < len(starts) else None
        if f["end"] and (nxt is None or f["end"] < nxt - 50):
            body += f"<{_fmt_ts(f['end'])}>"
        out.append(f"[{ts}]{body}")
        out += [f"[{ts}]{sub}" for sub in subs]      # 同時間的翻譯 / 拼音行照樣保留
    return "\n".join(out), has_words


def is_variant(d: dict, query_title: str) -> bool:
    """這筆結果是不是別的版本（Remix、英文版…）；查詢的歌名本身就有這些字時不算"""
    names = f"{d.get('trackName') or ''} {d.get('albumName') or ''}"
    found = {m.lower() for m in _VARIANT.findall(names)}
    if found - {m.lower() for m in _VARIANT.findall(query_title or "")}:
        return True
    # 日文歌名、歌詞卻完全沒有假名 → 多半是英文版 / 翻譯版（例如 オリオン 搜到 Orion 英文版）
    if _has_kana(query_title or ""):
        text = d.get("syncedLyrics") or d.get("plainLyrics") or ""
        if text and not _has_kana(text):
            return True
    return False


def _has_kana(s: str) -> bool:
    return any("\u3040" <= c <= "\u30ff" for c in s)


# ---------------------------------------------------------------------------
# LRCLIB 查詢 + 快取
# ---------------------------------------------------------------------------
class LyricsProvider:
    def __init__(self, cache_path: str | None = None):
        self.cache_path = cache_path or os.path.join(data_dir(), "lyrics_cache.json")
        self._lock = threading.Lock()
        self._session = requests.Session()
        self._session.headers["User-Agent"] = USER_AGENT
        try:
            with open(self.cache_path, encoding="utf-8") as f:
                self._cache: dict = json.load(f)
            if not isinstance(self._cache, dict):
                self._cache = {}
            # 檔案可能毀損或被改過：只保留格式正確的紀錄
            self._cache = {k: v for k, v in self._cache.items()
                           if isinstance(k, str) and isinstance(v, dict)
                           and isinstance(v.get("synced", ""), str) and isinstance(v.get("plain", ""), str)
                           and isinstance(v.get("pinned", False), bool)}
        except (OSError, ValueError):
            self._cache = {}

    def _save(self):
        if len(self._cache) > MAX_CACHE_ENTRIES:     # 只留最近的紀錄，避免檔案無限長大
            # 手動選擇的歌詞（pinned）永遠保留，只淘汰自動查到的舊紀錄
            pinned = {k: v for k, v in self._cache.items() if v.get("pinned")}
            auto = [kv for kv in self._cache.items() if not kv[1].get("pinned")]
            room = max(0, MAX_CACHE_ENTRIES - len(pinned))
            keep = sorted(auto, key=lambda kv: kv[1].get("ts", 0))[-room:] if room else []
            self._cache = {**dict(keep), **pinned}
        tmp = self.cache_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._cache, f, ensure_ascii=False)
        os.replace(tmp, self.cache_path)

    @staticmethod
    def cache_key(title, artist, duration) -> str:
        return f"{_norm(title)}|{_norm(artist)}|{round(duration or 0)}"

    def get(self, title: str, artist: str, album: str = "", duration: float = 0) -> Lyrics:
        key = self.cache_key(title, artist, duration)
        with self._lock:
            hit = self._cache.get(key)
        # 有同步歌詞的快取一律採用；純文字 / 查無的紀錄只採用新版存的（舊版查詢邏輯可能漏掉同步歌詞）
        if hit and hit.get("pinned"):          # 使用者手動選的版本最優先
            return self._to_lyrics(hit, "manual")
        if hit and hit.get("v", 1) >= CACHE_VERSION and (
                hit.get("synced") or hit.get("plain") or time.time() - hit.get("ts", 0) < NOT_FOUND_RETRY):
            return self._to_lyrics(hit, "cache")

        rec = self._fetch(title, artist, album, duration)
        if rec is None:            # 網路錯誤：不寫入快取，下次換歌回來會再試
            if hit and (hit.get("synced") or hit.get("plain")):
                return self._to_lyrics(hit, "cache")     # 舊版快取先頂著用
            return Lyrics(source="error")
        if hit and hit.get("synced") and not rec.get("synced"):
            rec = hit              # 重查反而沒找到同步歌詞：保留原本的
        rec["ts"] = time.time()
        rec["v"] = CACHE_VERSION
        with self._lock:
            self._cache[key] = rec
            try:
                self._save()
            except OSError as e:
                print("快取寫入失敗：", e)
        return self._to_lyrics(rec, rec.get("via", ""))

    # ---- 手動修正歌詞 ----
    def search(self, title: str, artist: str = "", duration: float = 0,
               alt_titles: tuple[str, ...] = ()) -> list[dict]:
        """給「選擇歌詞版本」視窗用：回傳 LRCLIB 的候選清單（有同步歌詞、長度接近的排前面）。
        title / artist 是使用者輸入的關鍵字，不做清理。網路錯誤會丟出例外。"""
        t, a = title.strip(), artist.strip()
        if not t and not a:
            return []
        params = []
        if t and a:
            params.append({"track_name": t, "artist_name": a})
        params.append({"q": f"{t} {a}".strip()})
        if t and a:
            params.append({"q": t})
        for alt in alt_titles:           # 例如片假名歌名的羅馬拼音（オリオン → Orion）
            alt = alt.strip()
            if alt and _norm(alt) != _norm(t):
                params.append({"q": f"{alt} {a}".strip()})
        results, seen = [], set()
        for p in params:
            for x in self._req("search", p) or []:
                if not isinstance(x, dict) or x.get("id") in seen:
                    continue
                if not (x.get("syncedLyrics") or x.get("plainLyrics")):
                    continue
                seen.add(x.get("id"))
                x["_lrc"], x["_word"] = enhance_synced(x)
                results.append(x)
        return sorted(results, key=lambda x: self._rank(x, round(duration or 0), t))[:100]

    @staticmethod
    def _rank(x: dict, dur: int, query_title: str):
        """排序用：同步歌詞 > 不是 Remix 等別的版本 > 長度相差 2 秒內 > 有逐字時間 > 長度差"""
        diff = abs((x.get("duration") or 0) - dur) if dur else 0
        word = x["_word"] if "_word" in x else enhance_synced(x)[1]
        return (not x.get("syncedLyrics"), is_variant(x, query_title), diff > 2, not word, diff)

    def current_record(self, title, artist, duration) -> dict | None:
        """這首歌目前快取的紀錄（看目前用的是哪一份、是不是手動選的）"""
        with self._lock:
            rec = self._cache.get(self.cache_key(title, artist, duration))
        return dict(rec) if rec else None

    def pin(self, title, artist, duration, result: dict):
        """把使用者選的版本永久記在這首歌上，之後不會被自動查詢蓋掉"""
        rec = self._rec(result, "manual")
        rec.update(pinned=True, ts=time.time(), v=CACHE_VERSION)
        with self._lock:
            self._cache[self.cache_key(title, artist, duration)] = rec
            self._save()

    def unpin(self, title, artist, duration):
        """取消手動選擇：刪掉這首歌的紀錄，下次會重新自動查詢"""
        with self._lock:
            self._cache.pop(self.cache_key(title, artist, duration), None)
            self._save()

    def forget(self, title, artist, duration):
        """「重新抓取歌詞」用：只刪自動查到的紀錄，手動選的保留"""
        with self._lock:
            rec = self._cache.get(self.cache_key(title, artist, duration))
            if rec and not rec.get("pinned"):
                self._cache.pop(self.cache_key(title, artist, duration), None)

    @staticmethod
    def _to_lyrics(rec: dict, source: str) -> Lyrics:
        return lyrics_from_lrc(rec.get("synced") or "", rec.get("plain") or "", source)

    def _req(self, path: str, params: dict):
        """回傳 JSON；404 回傳 None；其他錯誤丟出例外"""
        with self._session.get(f"{API}/{path}", params=params, timeout=TIMEOUT, stream=True) as r:
            if r.status_code == 404:
                return None
            r.raise_for_status()
            # 邊讀邊計算大小，超過上限就中止，避免異常的超大回應吃光記憶體
            body = bytearray()
            for chunk in r.iter_content(64 * 1024):
                body += chunk
                if len(body) > MAX_RESPONSE:
                    raise ValueError("LRCLIB 回應過大，已中止")
        return json.loads(body.decode("utf-8"))

    def _fetch(self, title, artist, album, duration) -> dict | None:
        t, a = clean_title(title, artist), clean_artist(artist)
        dur = round(duration) if duration else 0
        try:
            # 1) 精確查詢
            attempts = []
            if album and dur:
                attempts.append({"track_name": t, "artist_name": a, "album_name": album, "duration": dur})
            if dur:
                attempts.append({"track_name": t, "artist_name": a, "duration": dur})
            plain_fallback = None
            for p in attempts:
                d = self._req("get", p)
                if not d or d.get("instrumental"):
                    continue
                if d.get("syncedLyrics"):
                    return self._rec(d, "get")
                if d.get("plainLyrics") and plain_fallback is None:
                    # 只有純文字：先記下來當備案，繼續找有沒有別人上傳的同步版本
                    plain_fallback = d

            # 2) 模糊搜尋：先用欄位搜尋，再用 q= 全文搜尋，結果累積起來一起挑
            results, seen = [], set()
            best = None
            for p in ({"track_name": t, "artist_name": a}, {"q": f"{t} {a}"}, {"q": t}):
                for x in self._req("search", p) or []:
                    if x.get("id") not in seen:
                        seen.add(x.get("id"))
                        results.append(x)
                best = self._choose(results, dur, t)
                if best and best.get("syncedLyrics"):
                    return self._rec(best, "search")

            # 3) 都沒有同步歌詞 → 退回純文字
            if plain_fallback:
                return self._rec(plain_fallback, "get")
            if best:
                return self._rec(best, "search")
            return {"synced": "", "plain": "", "via": "notfound"}
        except (requests.RequestException, ValueError) as e:
            print("LRCLIB 查詢失敗：", e)
            return None

    @staticmethod
    def _choose(results: list, dur: int, query_title: str = ""):
        """有同步歌詞優先，避開 Remix 等別的版本，其次長度接近、有逐字時間；長度差超過 15 秒視為不同版本"""
        def k(x):
            return LyricsProvider._rank(x, dur, query_title)
        cands = [x for x in results if (x.get("syncedLyrics") or x.get("plainLyrics"))]
        if dur:
            cands = [x for x in cands if abs((x.get("duration") or 0) - dur) <= 15]
        return min(cands, key=k, default=None)

    @staticmethod
    def _rec(d: dict, via: str) -> dict:
        lrc, word = (d["_lrc"], d["_word"]) if "_lrc" in d else enhance_synced(d)
        return {"synced": lrc, "plain": d.get("plainLyrics") or "", "word": word,
                "via": via, "id": d.get("id"),
                "match": f"{d.get('trackName')} / {d.get('artistName')} / {d.get('duration')}s"}


# ---------------------------------------------------------------------------
# 單獨執行：查一首歌並印出結果
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    if len(sys.argv) < 3:
        print('用法：python lyrics.py "歌名" "歌手" ["專輯"] [長度秒數]')
        sys.exit(1)
    title, artist = sys.argv[1], sys.argv[2]
    album = sys.argv[3] if len(sys.argv) > 3 else ""
    dur = float(sys.argv[4]) if len(sys.argv) > 4 else 0
    print("清理後：", clean_title(title, artist), "/", clean_artist(artist))
    t0 = time.time()
    ly = LyricsProvider().get(title, artist, album, dur)
    print(f"來源：{ly.source}，耗時 {time.time() - t0:.2f}s，同步歌詞 {len(ly.lines)} 行")
    for sec, txt in ly.lines[:10]:
        print(f"  [{int(sec // 60):02d}:{sec % 60:05.2f}] {txt}")
    if not ly.synced and ly.plain:
        print("（只有純文字歌詞）\n" + ly.plain[:300])
