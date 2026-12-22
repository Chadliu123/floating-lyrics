import json

import main
from song_offsets import SongOffsets


def test_sanitize_defaults_and_ranges():
    c = main._sanitize(None)
    assert c["hl_rgb"] == main.HL_COLORS[0][1] and c["text_color"] == "#FFFFFF"
    c = main._sanitize({"font_size": 10 ** 9, "width": -5, "offset": 999, "bg_level": 7,
                        "x": 10 ** 9, "song_info": 5, "text_color": "red", "karaoke": "yes",
                        "evil": "rm -rf", "hl_rgb": "#12ab34"})
    assert c["font_size"] == 96 and c["width"] == 300 and c["offset"] == 30.0
    assert c["bg_level"] == 3 and c["x"] is None and c["song_info"] == 2
    assert c["text_color"] == "#FFFFFF" and c["karaoke"] is True and "evil" not in c
    assert c["hl_rgb"] == "#12ab34"


def test_song_offsets_roundtrip(tmp_path):
    p = str(tmp_path / "o.json")
    s = SongOffsets(p)
    assert s.get("オリオン", "YOASOBI", 207) == 0.0
    assert s.set("オリオン", "YOASOBI", 207, 9.46) == 9.5
    assert s.set("UNDEAD", "YOASOBI", 183, -99) == -30.0
    s2 = SongOffsets(p)
    assert s2.get("オリオン", "YOASOBI", 207) == 9.5
    assert s2.get("オリオン", "YOASOBI", 225) == 0.0          # 不同長度（例如 MV 版）分開記
    s2.set("オリオン", "YOASOBI", 207, 0)                      # 歸零 = 刪除紀錄
    assert len(SongOffsets(p)) == 1


def test_song_offsets_corrupt_and_cap(tmp_path, monkeypatch):
    p = tmp_path / "o.json"
    p.write_text(json.dumps({"a|b|1": 2.0, "bad": "x", "big": 999, "bool": True}), encoding="utf-8")
    assert len(SongOffsets(str(p))) == 1
    import song_offsets
    monkeypatch.setattr(song_offsets, "MAX_ENTRIES", 3)
    s = SongOffsets(str(p))
    for i in range(5):
        s.set(f"t{i}", "a", 1, 1)
    assert len(s) == 3 and s.get("t4", "a", 1) == 1.0 and s.get("t0", "a", 1) == 0.0
