import dataclasses

import korean as K

CASES = {
    "사랑해": "saranghae", "사랑을": "sarangeul", "있어": "isseo", "합니다": "hamnida",
    "작년": "jangnyeon", "신라": "silla", "설날": "seollal", "심리": "simni", "독립": "dongnip",
    "좋다": "jota", "축하": "chuka", "않고": "anko", "좋아": "joa", "싫어": "sireo",
    "같이": "gachi", "굳이": "guji", "읽어": "ilgeo", "좋습니다": "josseumnida", "놓는": "nonneun",
    "않는": "anneun", "입학": "ipak", "밝히다": "balkida", "없어": "eopseo", "보고싶어": "bogosipeo",
    "빛나는": "binnaneun", "꽃잎": "kkochip", "몰라": "molla", "괜찮아": "gwaenchana",
    "끝이": "kkeuchi", "거짓말": "geojinmal",
}


def test_pronunciation_rules():
    for word, want in CASES.items():
        assert K.romanize_word(word) == want, word


def test_line_keeps_other_text():
    assert K.to_roman("Oh my love, 너를 사랑해! 2024") == "Oh my love, neoreul saranghae! 2024"
    assert K.to_roman("I love you") == ""
    assert K.to_roman("") == ""


def test_is_korean():
    assert K.is_korean(["너를 사랑해", "보고 싶어", "같이 있어요"])
    assert not K.is_korean(["告白氣球", "塞納河畔", "Hello"])
    assert not K.is_korean(["Hello"] * 20 + ["사랑해"])
    assert K.romanize_lines(["告白氣球"]) == []


def test_is_roman():
    assert K.is_roman("neoreul saranghae")
    assert not K.is_roman("I love you so much")
    assert not K.is_roman("너를 사랑해")


def test_window_shows_korean_romanization(qapp):
    import main
    from lyrics import Lyrics
    from media_info import NowPlaying

    np = NowPlaying("a", "Song", "Art", "", 200, 11, True)
    win = main.LyricsWindow(dict(main.DEFAULT_CONFIG), type("W", (), {"get": lambda s: None})())
    ly = Lyrics(lines=[(10, "너를 사랑해"), (12, "같이 있어요"), (14, "보고 싶어"),
                       (16, "꿈속에서\nkkumsogeseo"), (18, "Hello\n안녕")])
    ly.romaji = K.romanize_lines([t.split("\n", 1)[0] for _, t in ly.lines])
    win.lyrics = ly
    win.track_key = np.key
    cur, roma, nxt, _ = win.compute_lines(np)
    assert (cur, roma, nxt) == ("너를 사랑해", "neoreul saranghae", "같이 있어요")
    # 歌詞檔本來就附韓文拼音 → 用附的拼音，不當成翻譯
    cur, roma, nxt, _ = win.compute_lines(dataclasses.replace(np, position=16.5))
    assert (cur, roma, nxt) == ("꿈속에서", "kkumsogeseo", "Hello")
    win.cfg["romaji"] = False
    assert win.compute_lines(np)[1] == ""
    win.tray.hide()
    win.close()
