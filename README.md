# 懸浮動態歌詞（Floating Lyrics）

在 Windows 桌面上浮動顯示「隨播放進度同步」的歌詞。支援 th-ch/youtube-music 桌面版，也支援在 Chrome / Edge 播放 YouTube Music。

- 播放資訊：Windows SMTC（系統媒體控制）
- 歌詞來源：[LRCLIB](https://lrclib.net)（免費、免金鑰）
- 介面：PySide6

## 檔案

| 檔案 | 內容 |
|---|---|
| `main.py` | 懸浮視窗、右鍵選單、系統匣圖示、設定存檔 |
| `media_info.py` | 讀取 SMTC、推算目前播放秒數（可單獨執行測試） |
| `lyrics.py` | 歌名清理、LRCLIB 查詢、LRC 解析、快取（可單獨執行測試） |
| `romaji.py` | 日文歌詞轉羅馬拼音（可單獨執行測試） |
| `%APPDATA%\FloatingLyrics\config.json` | 自動產生：位置、字級、背景、時間偏移、鎖定、變色設定 |
| `%APPDATA%\FloatingLyrics\lyrics_cache.json` | 自動產生：歌詞快取 |

設定與快取放在專屬資料夾，不會和 exe 旁邊其他程式的檔案互相干擾。右鍵選單的「開啟設定資料夾」可以直接打開它。

## 直接下載（不用裝 Python）

每次推送到 `main` 分支，GitHub Actions 都會在 Windows 上自動打包，並發布到這個 repo 的 **Releases → latest**。
下載 `FloatingLyrics-windows.zip`，**整個解壓縮**後，打開 `FloatingLyrics` 資料夾，雙擊 `FloatingLyrics.exe` 即可執行。

> `FloatingLyrics.exe` 要和旁邊的 `_internal` 資料夾放在一起，不能只把 exe 單獨拿出來。想放桌面的話，請對 exe 按右鍵 →「傳送到 → 桌面（建立捷徑）」。

> 這個 exe 沒有數位簽章，第一次執行時 Windows 可能跳出「Windows 已保護您的電腦」，按「其他資訊 → 仍要執行」即可。

## 安裝（從原始碼執行）

需要 Windows 10/11 與 Python 3.10 以上（建議 3.12）。

```bat
cd floating-lyrics
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## 分階段測試

**1. 測試 SMTC：** 先播放一首歌，然後執行：

```bat
python media_info.py
```

會列出所有媒體來源，接著每秒印出「歌名 / 歌手 / 專輯 / 目前秒數 / 長度」。
請確認秒數有持續往前走、暫停時有停住、拖動進度條後有跳過去。

**2. 測試 LRCLIB：**

```bat
python lyrics.py "【MV】米津玄師 - Lemon" "米津玄師" "STRAY SHEEP" 255
```

會印出清理後的歌名、命中來源（get / search / cache / notfound）與前 10 行歌詞。

**3. 執行主程式：**

```bat
python main.py
```

除錯時用 `python`；平常可用 `pythonw main.py`，不會開黑色主控台視窗。

## 操作

- **拖曳**：左鍵按住歌詞視窗拖曳，位置會自動記住。背景設成「全透明」也拖得動。
- **右鍵選單**（視窗上或系統匣的 ♪ 圖示）：
  - 字體放大 / 縮小
  - 背景：全透明 → 淡 → 中 → 深（循環切換）
  - 卡拉 OK 逐字變色（開／關）、變色顏色：青 → 粉 → 金 → 綠
  - 日文加註羅馬拼音（開／關）
  - 歌詞提早 / 延後 0.5 秒、偏移歸零
  - 鎖定位置（滑鼠穿透）：鎖定後點擊會穿過歌詞視窗。**要解鎖請在系統匣的 ♪ 圖示按右鍵**
  - 重新抓取歌詞（刪掉這首歌的快取再查一次）
  - 結束
- 換歌時自動重抓歌詞；暫停時變淡；沒有媒體時淡出隱藏。

### 日文羅馬拼音

- 用 [cutlet](https://github.com/polm/cutlet)（MeCab 斷詞 + UniDic 詞典）依上下文判斷讀音，例如「君」→ kimi、助詞「は」→ wa。
- 整首歌有一定比例的句子含假名才算日文歌；中文歌不會出現拼音列。
- 歌詞檔本身就附羅馬拼音時，優先使用歌詞檔的版本。
- 自動轉換偶爾會念錯漢字的讀音（尤其是歌詞特有的唸法），這是詞典判斷的限制。

### 卡拉 OK 逐字變色怎麼算

- LRCLIB 的同步歌詞大多只有「每句開始時間」，所以一句之內的進度是推算的：從這句開始到下一句開始平均推進；若中間是長間奏，就依字數估計演唱時間（中日韓文字每字約 0.45 秒）。
- 若歌詞是增強型 LRC（帶有 `<mm:ss.xx>` 逐字時間），會照每個字的時間精確變色。
- 變色整體太早或太晚時，用「歌詞提早／延後 0.5 秒」調整，和換句時間一起校正。

## 為什麼選 PySide6 而不是 tkinter

- **真正的逐像素透明**：PySide6 的 `WA_TranslucentBackground` 支援半透明背景、反鋸齒文字與描邊。tkinter 在 Windows 只能用 `-transparentcolor` 把某個顏色挖空，文字邊緣會有一圈色邊，也做不出半透明背景。
- **滑鼠穿透**：Qt 內建 `WindowTransparentForInput`。tkinter 要自己呼叫 Win32 API。
- **系統匣、高 DPI、淡入淡出**都是內建功能，跨執行緒用 signal 傳資料也比較穩。
- 缺點是 exe 比較大（約 40–60 MB）。

## 打包成 exe

```bat
pip install pyinstaller
pyinstaller --noconfirm --noconsole --name FloatingLyrics --collect-all winrt --collect-all cutlet --collect-all fugashi --collect-data unidic_lite --hidden-import unidic_lite --exclude-module tkinter --add-binary ".venv\Lib\site-packages\fugashi.libs\*;fugashi.libs" main.py
```

產出在 `dist\FloatingLyrics\` 資料夾（`FloatingLyrics.exe` 加上 `_internal`）。
這裡用「資料夾版」而不是 `--onefile`：日文詞典有 248 MB，單一 exe 每次啟動都要先解壓到暫存資料夾，會慢好幾秒。
如果打包後抓不到歌曲，先拿掉 `--noconsole` 重新打包，就能從主控台看到錯誤訊息。

## 常見問題

- **秒數不準 / 歌詞早晚了一點**：用右鍵選單的 ±0.5 秒調整，偏移量會存進設定檔。
- **抓不到歌曲**：執行 `python media_info.py` 看看來源清單裡有沒有你的播放器。瀏覽器需要開啟「硬體媒體按鍵處理」（Chrome 預設開啟）。
- **找不到歌詞**：LRCLIB 是社群資料庫，冷門歌曲可能沒有。查無結果會快取一天，要馬上重試請用「重新抓取歌詞」。
