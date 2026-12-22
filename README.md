# 懸浮動態歌詞（Floating Lyrics）

在 Windows 桌面上浮動顯示「隨播放進度同步」的歌詞。支援 th-ch/youtube-music 桌面版，也支援在 Chrome / Edge 播放 YouTube Music。

- 播放資訊：Windows SMTC（系統媒體控制）
- 歌詞來源：[LRCLIB](https://lrclib.net)（免費、免金鑰）
- 介面：PySide6

**[⬇ 下載最新版（Windows）](https://github.com/Chadliu123/floating-lyrics/releases/tag/latest)**

## 畫面

![卡拉 OK 逐字變色、日文羅馬拼音、換歌時顯示歌名](docs/demo.gif)

卡拉 OK 逐字變色、日文自動加註羅馬拼音，換歌時上方會短暫顯示歌名。背景框會貼合文字長短自動縮放。

| 中文歌、米白字＋粉色變色 | 全透明背景、深色字（自動白色描邊） |
|---|---|
| ![中文歌](docs/style-chinese.png) | ![全透明背景](docs/style-transparent.png) |

<details>
<summary>右鍵選單（點擊展開）</summary>

![右鍵選單](docs/menu.png)

</details>

> 以上畫面由 `tools/make_demo.py` 直接呼叫程式本身的繪圖程式產生；歌詞為示範用的原創文字。
> 實際字型依系統而定（Windows 上是微軟正黑體 / Yu Gothic UI）。

## 檔案

| 檔案 | 內容 |
|---|---|
| `main.py` | 懸浮視窗、右鍵選單、系統匣圖示、設定存檔 |
| `media_info.py` | 讀取 SMTC、推算目前播放秒數（可單獨執行測試） |
| `lyrics.py` | 歌名清理、LRCLIB 查詢、LRC 解析、快取（可單獨執行測試） |
| `lyrics_picker.py` | 「選擇歌詞版本」視窗（手動修正歌詞） |
| `settings_dialog.py` | 「設定」視窗 |
| `song_offsets.py` | 每首歌各自的時間偏移 |
| `applog.py` | 記錄檔（訊息與錯誤） |
| `tests/` | 自動化測試（pytest） |
| `updater.py` | 檢查更新、下載並驗證新版、自動替換檔案 |
| `build_info.py` | 版本號（打包時自動寫入） |
| `autostart.py` | 開機自動啟動（寫入目前使用者的登錄檔 Run 機碼） |
| `romaji.py` | 日文歌詞轉羅馬拼音、詞典下載與驗證（可單獨執行測試） |
| `requirements-lock.txt` | 打包用的固定套件版本 |
| `LICENSE`、`THIRD_PARTY_NOTICES.md`、`licenses/` | 本程式授權（MIT）與第三方元件授權 |
| `tools/collect_licenses.py` | 打包時收集各套件的授權檔 |
| `tools/make_demo.py`、`docs/` | 產生 README 示範畫面（需要 `pip install pillow`） |
| `%APPDATA%\FloatingLyrics\config.json` | 自動產生：位置、字級、背景、基準偏移、鎖定、變色設定 |
| `%APPDATA%\FloatingLyrics\song_offsets.json` | 自動產生：每首歌各自的時間偏移 |
| `%APPDATA%\FloatingLyrics\floatinglyrics.log` | 自動產生：記錄檔 |
| `%APPDATA%\FloatingLyrics\lyrics_cache.json` | 自動產生：歌詞快取 |

設定與快取放在專屬資料夾，不會和 exe 旁邊其他程式的檔案互相干擾。右鍵選單的「開啟設定資料夾」可以直接打開它。

## 直接下載（不用裝 Python）

每次推送到 `main` 分支，GitHub Actions 都會在 Windows 上自動打包，並發布到這個 repo 的 **Releases → latest**。
下載 `FloatingLyrics-windows.zip`，**整個解壓縮**後，打開 `FloatingLyrics` 資料夾，雙擊 `FloatingLyrics.exe` 即可執行。

> 第一次播放日文歌時，會自動下載日文詞典（約 45 MB，只需一次）來顯示羅馬拼音；不聽日文歌就不會下載。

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
- **右鍵選單**（視窗上或系統匣的 ♪ 圖示）只放常用功能：
  - 這首歌提早 / 延後 0.5 秒、這首歌偏移歸零（**每首歌各自記住**，見下方「時間偏移」）
  - 鎖定位置（滑鼠穿透）：鎖定後點擊會穿過歌詞視窗。解鎖方式有三種：
    - 按 **`Ctrl + Alt + L`**（任何時候都有效，再按一次又會鎖定）
    - **雙擊**系統匣的 ♪ 圖示
    - 在系統匣的 ♪ 圖示按右鍵，取消勾選「鎖定位置」
    - 找不到 ♪ 圖示？點工作列右下角的「^」展開隱藏的圖示
  - 選擇歌詞版本…（手動修正）：歌詞抓錯時自己挑，見下方「手動修正歌詞」
  - 重新抓取歌詞（刪掉這首歌的快取再查一次；手動選的版本不受影響）
  - 設定…：所有外觀與行為設定（見下方）
  - 檢查更新…：有新版時可一鍵下載並更新（見下方說明）
  - 關於懸浮歌詞：版本號、作者、專案網址、授權
  - 結束
- **設定視窗**（右鍵 →「設定…」），改了立即生效，不用按套用：
  - **外觀**：字體大小、視窗寬度、背景深淺（全透明／淡／中／深）、背景貼合文字寬度、文字顏色、卡拉 OK 變色顏色（預設色或「自訂…」調色盤；深色字會自動改用白色描邊）、外觀恢復預設值
  - **顯示**：卡拉 OK 逐字變色、顯示歌名（不顯示／換歌時 6 秒／一直顯示）、日文加註羅馬拼音
  - **時間**：所有歌曲的基準偏移、這首歌的偏移
  - **一般**：開機自動啟動、鎖定位置、開啟設定資料夾、開啟記錄檔
- 換歌時自動重抓歌詞；暫停時變淡；沒有媒體時淡出隱藏。

### 時間偏移

- 同一首歌的不同音源（MV、專輯版）前奏長短常常不一樣，所以偏移**每首歌各自記住**：右鍵「這首歌提早／延後 0.5 秒」調好後，下次播放同一首歌會自動套用，不影響其他歌。
- 設定視窗的「所有歌曲的基準偏移」套用到每一首歌（例如藍牙耳機有固定延遲時）。實際偏移 = 基準 + 這首歌的偏移。
- 歌詞整首差了好幾秒，多半是抓到前奏長度不同的版本，用「選擇歌詞版本…」換一份比較準。

### 記錄檔

- 程式的運作訊息與錯誤會寫到 `%APPDATA%\FloatingLyrics\floatinglyrics.log`（最多約 512 KB，會自動輪替，不會無限長大）。
- 遇到問題時，在「設定 → 一般 → 開啟記錄檔」可以直接打開，回報問題時附上最後幾十行最有幫助。
- 記錄檔只存在你的電腦，不會上傳；內容包含播放的歌名與歌詞查詢結果。

### 手動修正歌詞

自動抓到的歌詞不對（別首同名歌、不同版本、只有純文字）時，在右鍵選單點「**選擇歌詞版本…**」：

![選擇歌詞版本視窗](docs/picker.png)

1. 搜尋欄已帶入目前的歌名和歌手，可以自己改關鍵字（例如改成原文或英文歌名、只留歌名）再按「搜尋」。
2. 結果中有同步歌詞、長度接近的排在前面；Remix、英文版、Live 等別的版本排在後面。「長度」會標出和正在播放的歌差幾秒，差很多的多半是別的版本（灰字）。✔ 是目前使用的那一份。
   - 「**第一句**」是第一句歌詞出現的秒數。同一首歌在 LRCLIB 上常有前奏長短不同的版本（例如 YOASOBI〈オリオン〉有 1.2 秒和 10.7 秒兩種），聽一下你的音源第一句大約幾秒開始唱，挑對得上的那份，整首就不會一直提早或延後。
   - 「歌詞」欄標「**逐字同步**」的，卡拉 OK 會照每個字的時間變色。
   - 片假名歌名會自動再用羅馬拼音搜一次（オリオン → Orion），找到用英文歌名上傳的版本。
3. 點一筆可以在下方預覽歌詞，**雙擊**或按「**套用**」就會立刻換上。
4. 選擇會永久記住，之後重播這首歌也會用你選的版本，「重新抓取歌詞」也不會蓋掉。
5. 想取消時再開一次視窗，按「**恢復自動選擇**」。

視窗開著時歌詞照常播放，可以邊聽邊比對。

### 日文羅馬拼音

- 用 [cutlet](https://github.com/polm/cutlet)（MeCab 斷詞 + UniDic 詞典）依上下文判斷讀音，例如「君」→ kimi、助詞「は」→ wa。
- 詞典（unidic-lite，解壓後 248 MB）不隨程式附帶，第一次遇到日文歌時才從 PyPI 下載到 `%APPDATA%\FloatingLyrics`，並以 SHA-256 驗證。
- 整首歌有一定比例的句子含假名才算日文歌；中文歌不會出現拼音列。
- 歌詞檔本身就附羅馬拼音時，優先使用歌詞檔的版本。
- 自動轉換偶爾會念錯漢字的讀音（尤其是歌詞特有的唸法），這是詞典判斷的限制。

### 卡拉 OK 逐字變色怎麼算

- LRCLIB 網站上標示「**Word Synced**」的歌詞有每個字的時間，程式會照每個字精確變色（也支援增強型 LRC 的 `<mm:ss.xx>` 逐字時間）。自動挑選時，條件差不多的版本會優先選逐字同步的。
- 逐字資料必須和同步歌詞逐句對得上（文字相同、時間相近）才採用。LRCLIB 上偶爾有人把英文版的逐字資料混進日文版，這種會被略過，只用它的整句時間。
- 只有「每句開始時間」的歌詞，一句之內的進度是推算的：從這句開始到下一句開始平均推進；若中間是長間奏，就依字數估計演唱時間（中日韓文字每字約 0.45 秒）。有提供真正的句尾時間時，會照句尾時間推進。
- 變色整體太早或太晚時，用「歌詞提早／延後 0.5 秒」調整，和換句時間一起校正。

## 為什麼選 PySide6 而不是 tkinter

- **真正的逐像素透明**：PySide6 的 `WA_TranslucentBackground` 支援半透明背景、反鋸齒文字與描邊。tkinter 在 Windows 只能用 `-transparentcolor` 把某個顏色挖空，文字邊緣會有一圈色邊，也做不出半透明背景。
- **滑鼠穿透**：Qt 內建 `WindowTransparentForInput`。tkinter 要自己呼叫 Win32 API。
- **系統匣、高 DPI、淡入淡出**都是內建功能，跨執行緒用 signal 傳資料也比較穩。
- 缺點是 exe 比較大（約 40–60 MB）。

## 打包成 exe

```bat
pip install -r requirements-lock.txt
pyinstaller --noconfirm --noconsole --name FloatingLyrics --collect-all winrt --collect-all cutlet --collect-all fugashi --exclude-module tkinter --exclude-module unidic_lite --add-binary ".venv\Lib\site-packages\fugashi.libs\*;fugashi.libs" main.py
```

打包前可以先跑自動化測試（完全不連網，約 1 秒）：

```bat
pip install -r requirements-dev.txt
python -m pytest -q tests
```

產出在 `dist\FloatingLyrics\` 資料夾（`FloatingLyrics.exe` 加上 `_internal`）。
GitHub Actions 打包時還會移除用不到的 Qt 元件（軟體 OpenGL、QML、PDF、網路等），詳見 `.github/workflows/build.yml`。

### 開機自動啟動

- 在「設定 → 一般」勾選「**開機自動啟動**」，下次登入 Windows 時就會自動執行，沒有播放音樂時視窗會隱藏，只留系統匣圖示。
- 做法是 Windows 標準的「目前使用者 Run 機碼」（`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`），不需要系統管理員權限。也會出現在「設定 → 應用程式 → 啟動」和工作管理員的「啟動應用程式」，在那邊關掉也可以。
- 把程式資料夾搬到別的位置後，只要從新位置開啟一次，開機啟動的路徑就會自動更新。
- **要刪除程式前，請先取消勾選**，否則登錄檔會留下一筆指向已刪除檔案的紀錄（無害，但可以在「設定 → 應用程式 → 啟動」看到）。

### 檢查更新與自動更新

- 右鍵選單點「**檢查更新…**」，程式會到 GitHub 查最新版的版本號（每次打包自動編號，例如 `v1.1.35`）。
- 有新版時按「**下載並更新**」：下載 → 驗證 SHA-256 → 程式自動關閉 → 換上新檔案 → 自動重新開啟。設定、歌詞快取、手動選的歌詞版本、開機自動啟動都會保留。
- 安全措施：只從 github.com 下載；SHA-256 不符就刪除檔案並中止；解壓時擋掉 `..` 之類的不安全路徑；只替換程式本身的檔案，你自己放在資料夾裡的其他檔案不會被刪。
- 程式放在 Program Files 這類沒有寫入權限的資料夾時無法自動更新，會改為提示你手動下載。
- 從原始碼執行時不會自動更新，請用 `git pull`。
- 這個功能是從 v1.1 開始才有：更早的版本請先手動下載一次新版，之後就能在程式裡直接更新。
- 只有你點「檢查更新」時才會連線到 GitHub，程式不會在背景自己檢查。

## 隱私與資安

**會連線到哪裡：**
- `lrclib.net`：查歌詞時送出歌名、歌手、專輯、歌曲長度。
- `files.pythonhosted.org`（PyPI）：第一次需要羅馬拼音時下載日文詞典。
- `api.github.com`、`github.com`：只有點「檢查更新」時才連線，查詢與下載新版。
- 不收集、不上傳任何其他資料，也沒有使用統計。

**程式本身的防護：**
- 只使用 HTTPS 並驗證憑證；回應大小有上限（歌詞 5 MB、詞典 64 MB）。
- 日文詞典以寫死的 SHA-256 驗證，不符就捨棄；解壓時擋掉路徑穿越與特殊檔案。
- 設定檔、快取檔讀入時會驗證格式與數值範圍，毀損或被竄改也不會讓程式出錯或卡死。
- 歌詞一律當純文字繪製，不解析 HTML。
- 只允許同時執行一個，避免互相覆寫檔案。

**打包流程（供應鏈）：**
- 套件以 `requirements-lock.txt` 固定版本；GitHub Actions 以 commit SHA 固定版本。
- 每次打包都跑 [bandit](https://github.com/PyCQA/bandit)（程式碼）與 [pip-audit](https://github.com/pypa/pip-audit)（已知漏洞），有問題就中止，不會發布。
- 打包工作只有唸讀權限；發布工作才有寫入權限，而且不執行任何第三方套件。
- Dependabot 每週檢查套件與 Actions 的更新。

**驗證下載的檔案：** Releases 頁面有附 zip 的 SHA-256，在 PowerShell 執行以下指令比對：

```powershell
Get-FileHash FloatingLyrics-windows.zip
```

**已知限制：** exe 沒有數位簽章（需付費購買憑證），所以第一次執行時 Windows SmartScreen 會跳出警告。

## 常見問題

- **秒數不準 / 歌詞早晚了一點**：用右鍵選單的「這首歌提早／延後 0.5 秒」調整，會記在這首歌上；每首歌都差一樣多（例如藍牙耳機延遲）就改「設定 → 時間 → 基準偏移」。
- **出問題想回報**：「設定 → 一般 → 開啟記錄檔」，附上最後幾十行。
- **支援哪些播放器**：程式讀的是 Windows 的媒體控制（按音量鍵時左上角跳出的歌名小方塊）。有出現在那裡的都支援，例如 YouTube Music、瀏覽器裡的 YouTube / Spotify / KKBOX 網頁版、Spotify 桌面版。一般 YouTube 影片的標題和 MV 前奏比較雜，查錯或時間不準時用「選擇歌詞版本…」修正。
- **同時開好幾個播放器**：以正在播放的為準（同時播放時 YouTube Music 優先）；全部暫停時維持上一個。
- **抓不到歌曲**：執行 `python media_info.py` 看看來源清單裡有沒有你的播放器。瀏覽器需要開啟「硬體媒體按鍵處理」（Chrome 預設開啟）。
- **找不到歌詞**：LRCLIB 是社群資料庫，冷門歌曲可能沒有。查無結果會快取一天，要馬上重試請用「重新抓取歌詞」。
- **歌詞抓錯首 / 版本不對**：用「選擇歌詞版本…」自己搜尋並套用正確的版本。
- **整首歌詞都差了好幾秒**：多半是抓到前奏長度不同的版本，用「選擇歌詞版本…」比對「第一句」欄挑對的；只差一點點的話用 ±0.5 秒調整。

## 授權

- 本程式以 [MIT 授權](LICENSE) 釋出：可以自由使用、修改、散布，包括商業用途，只要保留著作權與授權聲明。
- 發布的 zip 內含 Qt（LGPL-3.0）、MeCab（BSD）等第三方元件，各自的授權見 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)，
  授權全文收錄在 zip 內的 `licenses` 資料夾。
- 歌詞來自 LRCLIB，於執行時查詢，本程式不散布任何歌詞；歌詞著作權屬於各權利人。

