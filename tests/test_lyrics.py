import json
import os
import time

import pytest
import requests

import lyrics
from lyrics import (LyricsProvider, clean_artist, clean_title, enhance_synced, is_variant,
                    lyrics_from_lrc, parse_lrc, parse_lrc_full)


# ---------------------------------------------------------------- 歌名清理
@pytest.mark.parametrize("raw, artist, want", [
    ("【MV】米津玄師 - Lemon", "米津玄師", "Lemon"),
    ("YOASOBI「アイドル」Official Music Video", "YOASOBI", "アイドル"),
    ("Shape of You (Official Video)", "Ed Sheeran", "Shape of You"),
    ("告白氣球 feat. 某人", "周杰倫", "告白氣球"),
    ("Song | 某節目 LIVE", "X", "Song"),
    ("UNDEAD", "YOASOBI", "UNDEAD"),
])
def test_clean_title(raw, artist, want):
    assert clean_title(raw, artist) == want


def test_clean_artist_topic():
    assert clean_artist("YOASOBI - Topic") == "YOASOBI"


# ---------------------------------------------------------------- LRC 解析
def test_parse_basic_and_offset():
    lines = parse_lrc("[ar:x]\n[offset:500]\n[00:01.50]a\n[00:03.00]b")
    assert lines == [(1.0, "a"), (2.5, "b")]


def test_multiple_timestamps_and_merge():
    lines = parse_lrc("[00:01.00][00:05.00]副歌\n[00:03.00]主\n[00:03.00]翻譯")
    assert lines == [(1.0, "副歌"), (3.0, "主\n翻譯"), (5.0, "副歌")]


def test_enhanced_word_marks():
    lines, marks = parse_lrc_full("[00:01.00]<00:01.00>夢<00:01.40>なら<00:02.00>")
    assert lines == [(1.0, "夢なら")]
    assert marks[0] == [(1.0, 0), (1.4, 1), (2.0, 3)]
    ly = lyrics_from_lrc("[00:01.00]<00:01.00>夢<00:01.40>なら<00:02.00>")
    assert ly.sung_chars(0, 1.2) == pytest.approx(0.5)
    assert ly.sung_chars(0, 2.5) == 3


def test_line_progress_estimate():
    ly = lyrics_from_lrc("[00:00.00]あいう\n[00:10.00]次")
    assert ly.index_at(-1) == -1 and ly.index_at(5) == 0 and ly.index_at(10) == 1
    end = ly.line_end(0)
    assert 0.3 < end < 10       # 長間奏時不會把進度拖到下一句
    assert ly.sung_chars(0, end + 0.1) == 3


# ---------------------------------------------------------------- lyricsfile（逐字）
LF_OK = """lines:
- text: 何気ない こと
  start_ms: 1000
  end_ms: 2000
  words:
  - text: '何気ない '
    start_ms: 1000
  - text: こと
    start_ms: 1600
- text: 次
  start_ms: 5000
  end_ms: 6000
"""


def test_enhance_word_synced():
    lrc, word = enhance_synced({"syncedLyrics": "[00:01.00]何気ない こと\n[00:05.00]次", "lyricsfile": LF_OK})
    assert word
    ly = lyrics_from_lrc(lrc)
    assert [t for t, _ in ly.lines] == [1.0, 5.0]
    assert ly.lines[0][1] == "何気ない こと"
    assert (1.6, 5) in ly.marks[0] and (2.0, 7) in ly.marks[0]   # 逐字 + 真正的句尾


def test_enhance_rejects_other_language():
    """LRCLIB 上有人把英文版的逐字資料混進日文版：文字對不上就不採用"""
    lf = LF_OK.replace("何気ない こと", "Not a new sight").replace("'何気ない '", "'Not a new '") \
        .replace("text: こと", "text: sight")
    synced = "[00:01.00]何気ない こと\n[00:05.00]次"
    assert enhance_synced({"syncedLyrics": synced, "lyricsfile": lf}) == (synced, False)


def test_enhance_ignores_auto_end_and_keeps_blank_lines():
    lf = "lines:\n- text: a\n  start_ms: 1000\n  end_ms: 9000\n- text: b\n  start_ms: 9000\n"
    lrc, word = enhance_synced({"syncedLyrics": "[00:01.00]a\n[00:05.00]\n[00:09.00]b", "lyricsfile": lf})
    assert not word
    assert "<" not in lrc.splitlines()[0]          # end = 下一句開始，是自動填的，不採用
    assert lrc.splitlines()[1] == "[00:05.00]"      # 間奏的空白行保留


@pytest.mark.parametrize("bad", ["", "not: [yaml", "lines: 5", "a" * (lyrics.MAX_LYRICSFILE + 1), None, 123])
def test_enhance_bad_lyricsfile(bad):
    assert enhance_synced({"syncedLyrics": "[00:01.00]a", "lyricsfile": bad}) == ("[00:01.00]a", False)


def test_is_variant():
    assert is_variant({"trackName": "オリオン", "albumName": "Orion (PSYQUI Remix)"}, "オリオン")
    assert not is_variant({"trackName": "X (Remix)", "albumName": ""}, "X (Remix)")
    # 日文歌名、歌詞卻沒有任何假名 → 英文版
    assert is_variant({"trackName": "Orion", "syncedLyrics": "[00:01.00]Not a new sight"}, "オリオン")
    assert not is_variant({"trackName": "Orion", "syncedLyrics": "[00:01.00]何気ない"}, "オリオン")


# ---------------------------------------------------------------- 查詢與快取
def _rec(i, dur=200, synced=True, title="Song", album="A"):
    return {"id": i, "trackName": title, "artistName": "Art", "albumName": album, "duration": dur,
            "syncedLyrics": f"[00:01.00]line {i}" if synced else "", "plainLyrics": f"line {i}"}


class FakeAPI:
    def __init__(self, get=None, search=()):
        self.get, self.search, self.calls = get, list(search), []

    def __call__(self, path, params):
        self.calls.append((path, params))
        if path == "get":
            return self.get
        return self.search


@pytest.fixture
def provider(tmp_path):
    return LyricsProvider(str(tmp_path / "cache.json"))


def test_exact_get_synced(provider):
    provider._req = FakeAPI(get=_rec(1))
    ly = provider.get("Song", "Art", "A", 200)
    assert ly.lines == [(1.0, "line 1")] and ly.source == "get"
    assert provider.get("Song", "Art", "A", 200).source == "cache"


def test_plain_then_search_prefers_synced_close_duration(provider):
    provider._req = FakeAPI(get=_rec(1, synced=False),
                            search=[_rec(2, dur=260), _rec(3, dur=201), _rec(4, dur=200, album="Live Remix")])
    provider.get("Song", "Art", "", 200)
    assert provider.current_record("Song", "Art", 200)["id"] == 3   # Remix 排後面、長度差 >15 秒排除


def test_notfound_and_network_error(provider):
    provider._req = FakeAPI(get=None, search=[])
    assert provider.get("Song", "Art", "", 200).source == "notfound"

    def boom(*a):
        raise requests.ConnectionError("x")
    provider._req = boom
    assert provider.get("Other", "Art", "", 100).source == "error"
    assert provider.current_record("Other", "Art", 100) is None      # 網路錯誤不寫入快取


def test_old_cache_version_refetch_keeps_old_on_error(provider):
    key = provider.cache_key("Song", "Art", 200)
    provider._cache[key] = {"synced": "[00:01.00]old", "plain": "", "ts": time.time(), "v": 2}

    def boom(*a):
        raise requests.ConnectionError("x")
    provider._req = boom
    assert provider.get("Song", "Art", "", 200).lines == [(1.0, "old")]


def test_pin_unpin_forget(provider):
    provider._req = FakeAPI(get=_rec(1))
    provider.get("Song", "Art", "", 200)
    provider.pin("Song", "Art", 200, _rec(9))
    assert provider.get("Song", "Art", "", 200).source == "manual"
    provider.forget("Song", "Art", 200)                                 # 重新抓取不影響手動選的
    assert provider.current_record("Song", "Art", 200)["pinned"]
    again = LyricsProvider(provider.cache_path)                         # 重開程式也記得
    assert again.get("Song", "Art", "", 200).lines == [(1.0, "line 9")]
    provider.unpin("Song", "Art", 200)
    assert provider.current_record("Song", "Art", 200) is None


def test_eviction_keeps_pinned(provider, monkeypatch):
    monkeypatch.setattr(lyrics, "MAX_CACHE_ENTRIES", 5)
    provider.pin("Pinned", "Art", 1, _rec(1))
    for i in range(10):
        provider._cache[f"k{i}"] = {"synced": "", "plain": "", "ts": time.time() + i}
    provider._save()
    assert len(provider._cache) == 5 and provider.cache_key("Pinned", "Art", 1) in provider._cache


def test_corrupted_cache_file(tmp_path):
    p = tmp_path / "cache.json"
    p.write_text(json.dumps({"ok": {"synced": "", "plain": "x"}, "bad1": "str", "bad2": {"synced": 5},
                             "bad3": {"synced": "", "pinned": "yes"}}), encoding="utf-8")
    assert list(LyricsProvider(str(p))._cache) == ["ok"]
    p.write_text("{broken", encoding="utf-8")
    assert LyricsProvider(str(p))._cache == {}


def test_search_sorting(provider):
    word = dict(_rec(5), lyricsfile=LF_OK.replace("何気ない こと", "line 5").replace("'何気ない '", "'line '")
                .replace("text: こと", "text: '5'").replace("- text: 次\n  start_ms: 5000\n  end_ms: 6000\n", ""))
    provider._req = FakeAPI(search=[_rec(1, synced=False), _rec(2, dur=230), _rec(3, dur=201), word])
    ids = [x["id"] for x in provider.search("Song", "Art", 200)]
    assert ids[0] == 5          # 長度相同、有逐字時間 → 第一
    assert ids[-1] == 1         # 沒有同步歌詞 → 最後
