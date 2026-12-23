"""
korean.py — 韓文歌詞轉羅馬拼音（韓國「國語羅馬字表記法」Revised Romanization）

韓文字（諺文）本身就是拼音文字：每個字都能拆成「初聲（子音）＋中聲（母音）＋終聲（收尾子音）」，
所以不需要詞典，照規則就能轉換，也不用另外下載任何檔案。

為了顯示「實際唱出來的音」，會處理字與字相連時的主要發音變化（只在同一個詞裡，和官方表記法一致）：
  - 連音：收尾子音移到下一個字（사랑을 → sarangeul、있어 → isseo）
  - 鼻音化：합니다 → hamnida、작년 → jangnyeon
  - 流音化：신라 → silla、설날 → seollal
  - ㄹ 的鼻音化：심리 → simni、독립 → dongnip
  - 送氣化：좋다 → jota、축하 → chuka、않고 → anko
  - ㅎ 脫落：좋아 → joa、싫어 → sireo
  - 顎化：같이 → gachi、굳이 → guji
少數需要詞典才能判斷的例外（例如部分複合詞的 ㄴ 添加、緊音化）不處理，緊音化本來也不寫進羅馬拼音。

單獨執行本檔可測試：  python korean.py "사랑해요 같이 있어요"
"""

from __future__ import annotations

import re

_SYLLABLE = re.compile(r"[\uac00-\ud7a3]")             # 完整的韓文字（가～힣）
_WORD = re.compile(r"[\uac00-\ud7a3]+")

# 初聲 19 個、中聲 21 個、終聲 28 個（第 0 個是沒有收尾子音），順序依 Unicode 編碼
INITIALS = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
FINALS = ["", "ㄱ", "ㄲ", "ㄳ", "ㄴ", "ㄵ", "ㄶ", "ㄷ", "ㄹ", "ㄺ", "ㄻ", "ㄼ", "ㄽ", "ㄾ", "ㄿ", "ㅀ",
          "ㅁ", "ㅂ", "ㅄ", "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"]
VOWELS = ["a", "ae", "ya", "yae", "eo", "e", "yeo", "ye", "o", "wa", "wae", "oe", "yo",
          "u", "wo", "we", "wi", "yu", "eu", "ui", "i"]
VOWEL_I = 20                                             # ㅣ（顎化只發生在 ㅣ 前面）

ROMAN_INITIAL = {"ㄱ": "g", "ㄲ": "kk", "ㄴ": "n", "ㄷ": "d", "ㄸ": "tt", "ㄹ": "r", "ㅁ": "m",
                 "ㅂ": "b", "ㅃ": "pp", "ㅅ": "s", "ㅆ": "ss", "ㅇ": "", "ㅈ": "j", "ㅉ": "jj",
                 "ㅊ": "ch", "ㅋ": "k", "ㅌ": "t", "ㅍ": "p", "ㅎ": "h"}
ROMAN_FINAL = {"": "", "ㄱ": "k", "ㄴ": "n", "ㄷ": "t", "ㄹ": "l", "ㅁ": "m", "ㅂ": "p", "ㅇ": "ng"}

# 雙收尾子音：(留在原字的, 移到下一個字的)
SPLIT = {"ㄳ": ("ㄱ", "ㅅ"), "ㄵ": ("ㄴ", "ㅈ"), "ㄶ": ("ㄴ", "ㅎ"), "ㄺ": ("ㄹ", "ㄱ"), "ㄻ": ("ㄹ", "ㅁ"),
         "ㄼ": ("ㄹ", "ㅂ"), "ㄽ": ("ㄹ", "ㅅ"), "ㄾ": ("ㄹ", "ㅌ"), "ㄿ": ("ㄹ", "ㅍ"), "ㅀ": ("ㄹ", "ㅎ"),
         "ㅄ": ("ㅂ", "ㅅ")}
# 收尾子音單獨念時只有 7 種代表音
REPRESENT = {"": "", "ㄱ": "ㄱ", "ㄲ": "ㄱ", "ㅋ": "ㄱ", "ㄳ": "ㄱ", "ㄺ": "ㄱ",
             "ㄴ": "ㄴ", "ㄵ": "ㄴ", "ㄶ": "ㄴ",
             "ㄷ": "ㄷ", "ㅅ": "ㄷ", "ㅆ": "ㄷ", "ㅈ": "ㄷ", "ㅊ": "ㄷ", "ㅌ": "ㄷ", "ㅎ": "ㄷ",
             "ㄹ": "ㄹ", "ㄼ": "ㄹ", "ㄽ": "ㄹ", "ㄾ": "ㄹ", "ㅀ": "ㄹ",
             "ㅁ": "ㅁ", "ㄻ": "ㅁ",
             "ㅂ": "ㅂ", "ㅍ": "ㅂ", "ㅄ": "ㅂ", "ㄿ": "ㅂ",
             "ㅇ": "ㅇ"}
ASPIRATE = {"ㄱ": "ㅋ", "ㄷ": "ㅌ", "ㅂ": "ㅍ", "ㅈ": "ㅊ"}
NASAL = {"ㄱ": "ㅇ", "ㄷ": "ㄴ", "ㅂ": "ㅁ"}


def has_hangul(text: str) -> bool:
    return bool(_SYLLABLE.search(text or ""))


def is_korean(lines: list[str]) -> bool:
    """整首歌是不是韓文：含韓文字的句子夠多才算（避免歌名或一兩句客串被誤判）"""
    texts = [t for t in lines if t.strip()]
    if not texts:
        return False
    n = sum(1 for t in texts if _SYLLABLE.search(t))
    return n >= 3 or n >= len(texts) * 0.2


def _decompose(word: str) -> list[list]:
    """把一個詞拆成 [初聲, 中聲編號, 終聲] 的清單"""
    out = []
    for ch in word:
        code = ord(ch) - 0xAC00
        out.append([INITIALS[code // 588], (code % 588) // 28, FINALS[code % 28]])
    return out


def _link(cur: list, nxt: list):
    """處理前一個字的收尾子音與下一個字的初聲之間的發音變化（直接修改兩者）"""
    f, i = cur[2], nxt[0]
    if not f:
        return
    if i == "ㅇ":                                        # 下一個字沒有子音開頭 → 連音
        if f == "ㅇ":
            return
        if f == "ㅎ":                                    # 좋아 → 조아
            cur[2] = ""
            return
        if f in ("ㄶ", "ㅀ"):                            # 않아 → 아나、싫어 → 시러
            cur[2], nxt[0] = "", SPLIT[f][0]
            return
        if f in SPLIT:                                   # 읽어 → 일거
            cur[2], nxt[0] = SPLIT[f]
        else:                                            # 있어 → 이써
            cur[2], nxt[0] = "", f
        if nxt[1] == VOWEL_I and nxt[0] in ("ㄷ", "ㅌ"):  # 顎化：굳이 → 구지、같이 → 가치
            nxt[0] = "ㅈ" if nxt[0] == "ㄷ" else "ㅊ"
        return
    if f in ("ㅎ", "ㄶ", "ㅀ"):                          # 收尾有 ㅎ
        rest = SPLIT[f][0] if f in SPLIT else ""
        if i in ASPIRATE:                                # 좋다 → 조타、않고 → 안코
            cur[2], nxt[0] = rest, ASPIRATE[i]
            return
        if i == "ㅅ":                                    # 좋습니다 → 조씀니다
            cur[2], nxt[0] = rest, "ㅆ"
            return
        if i == "ㄴ":                                    # 놓는 → 논는、않는 → 안는
            cur[2] = rest or "ㄴ"
            if rest == "ㄹ":                             # 싫네 → 실레
                nxt[0] = "ㄹ"
            return
    if i == "ㅎ":                                        # 下一個字是 ㅎ 開頭
        first, moved = SPLIT.get(f, ("", f))
        r = REPRESENT.get(moved, "")
        if r in ASPIRATE:                                # 축하 → 추카、입학 → 이팍、밝히다 → 발키다
            cur[2], nxt[0] = first, ASPIRATE[r]
            return
    r = REPRESENT.get(f, "")
    if i == "ㄹ":
        if r == "ㄴ" or r == "ㄹ":                       # 신라 → 실라
            r = "ㄹ"
        else:                                            # 심리 → 심니、독립 → 동닙
            i = "ㄴ"
    elif i == "ㄴ" and r == "ㄹ":                        # 설날 → 설랄
        i = "ㄹ"
    if i in ("ㄴ", "ㅁ") and r in NASAL:                 # 합니다 → 함니다、작년 → 장년
        r = NASAL[r]
    cur[2], nxt[0] = r, i


def romanize_word(word: str) -> str:
    """把一個純韓文的詞轉成羅馬拼音"""
    syl = _decompose(word)
    for a, b in zip(syl, syl[1:]):
        _link(a, b)
    out = []
    for n, (i, v, f) in enumerate(syl):
        f = REPRESENT.get(f, f)
        # ㄹ 在收尾或接在收尾 ㄹ 後面念 l（설날 → seollal），在母音之間念 r（사랑 → sarang）
        ini = "l" if i == "ㄹ" and n > 0 and syl[n - 1][2] == "ㄹ" else ROMAN_INITIAL[i]
        out.append(ini + VOWELS[v] + ROMAN_FINAL[f])
    return "".join(out)


def to_roman(text: str) -> str:
    """把一句歌詞轉成羅馬拼音；不含韓文的句子回傳空字串。英文、數字、標點照原樣保留"""
    if not has_hangul(text):
        return ""
    r = _WORD.sub(lambda m: romanize_word(m.group()), text)
    r = re.sub(r"\s+([?!,.。、？！])", r"\1", r)
    return re.sub(r"\s+", " ", r).strip()


def romanize_lines(lines: list[str]) -> list[str]:
    """整首歌一次轉換；不是韓文歌就回傳空清單"""
    if not is_korean(lines):
        return []
    return [to_roman(t) for t in lines]


# 一個韓文羅馬拼音音節：(子音)母音(收尾)。用來辨認歌詞檔裡本來就附的拼音行（而不是英文翻譯）
_ONSET = r"(?:kk|tt|pp|ss|jj|ch|[gndrmbsjkthpl])?"
_VOWEL = r"(?:yae|yeo|wae|ae|ya|eo|ye|wa|oe|yo|wo|we|wi|yu|eu|ui|a|e|o|u|i)"
_CODA = r"(?:ng|[kntlmp])?"
_ROMAN_WORD = re.compile(rf"(?:{_ONSET}{_VOWEL}{_CODA})+")


def is_roman(text: str) -> bool:
    """這行是不是韓文的羅馬拼音（每個單字能不能拆成韓文音節，夠多單字符合才算）"""
    letters = [c for c in text if c.isalpha()]
    if not letters or sum(c.isascii() for c in letters) / len(letters) <= 0.9:
        return False
    words = re.findall(r"[a-z'-]+", text.lower())
    if not words:
        return False
    ok = sum(1 for w in words if _ROMAN_WORD.fullmatch(w.replace("'", "").replace("-", "")))
    return ok / len(words) >= 0.75


if __name__ == "__main__":
    import sys
    for s in sys.argv[1:] or ["사랑해요", "같이 있어요", "좋아한다고 말할래", "합니다", "신라", "독립"]:
        print(f"{s} → {to_roman(s)}")
