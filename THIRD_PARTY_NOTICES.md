# 第三方授權聲明 / Third-Party Notices

FloatingLyrics 本身的程式碼以 [MIT 授權](LICENSE) 釋出。
發布的 `FloatingLyrics-windows.zip` 內含下列第三方元件，各自依其授權條款散布；
各元件的授權全文收錄在 zip 內的 `licenses` 資料夾（打包時由 `tools/collect_licenses.py` 自動收集）。

The FloatingLyrics source code is released under the [MIT License](LICENSE).
The distributed `FloatingLyrics-windows.zip` bundles the third-party components below,
each distributed under its own license. Full license texts are included in the `licenses`
folder of the zip (collected automatically at build time by `tools/collect_licenses.py`).

## 隨程式散布的元件 / Bundled components

| 元件 Component | 授權 License | 原始碼 Source |
|---|---|---|
| Qt 6 / PySide6 / shiboken6 | LGPL-3.0-only | https://code.qt.io/ ・ https://download.qt.io/official_releases/QtForPython/ |
| Python 3.12（含其附帶的 OpenSSL、libffi、bzip2、xz 等） | PSF-2.0 及各元件授權（見 Python 的 LICENSE.txt） | https://www.python.org/ |
| PyInstaller bootloader | GPL-2.0-or-later，附 bootloader 例外條款 | https://github.com/pyinstaller/pyinstaller |
| pywinrt（winrt-runtime、winrt-Windows.*） | MIT | https://github.com/pywinrt/pywinrt |
| requests | Apache-2.0 | https://github.com/psf/requests |
| PyYAML | MIT | https://github.com/yaml/pyyaml |
| urllib3 | MIT | https://github.com/urllib3/urllib3 |
| certifi | MPL-2.0 | https://github.com/certifi/python-certifi |
| idna | BSD-3-Clause | https://github.com/kjd/idna |
| charset-normalizer | MIT | https://github.com/jawah/charset_normalizer |
| cutlet | MIT | https://github.com/polm/cutlet |
| fugashi | MIT | https://github.com/polm/fugashi |
| MeCab（fugashi 內附的 libmecab.dll） | BSD-3-Clause（MeCab 為 BSD/GPL/LGPL 三重授權，本程式採用 BSD） | https://taku910.github.io/mecab/ |
| jaconv | MIT | https://github.com/ikegami-yukino/jaconv |
| mojimoji | Apache-2.0 | https://github.com/studio-ousia/mojimoji |
| typing-extensions | PSF-2.0 | https://github.com/python/typing_extensions |
| Microsoft Visual C++ 執行階段（vcruntime140.dll 等） | Microsoft 可轉散發授權 | https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist |

### 關於 LGPL（Qt / PySide6）/ About the LGPL

Qt 與 PySide6 以 LGPL-3.0 授權使用，並以**動態連結**的方式載入：相關的 DLL 與模組以獨立檔案存放在
`FloatingLyrics\_internal\PySide6\` 資料夾，使用者可以自行替換成其他相容版本（包括自行修改後重新編譯的版本）。
Qt 與 PySide6 的完整原始碼可從上表連結取得；LGPL-3.0 全文見 `licenses/LGPL-3.0.txt`，其所引用的 GPL-3.0 全文見 `licenses/GPL-3.0.txt`。

Qt and PySide6 are used under the LGPL-3.0 and are **dynamically linked**: their DLLs and modules are separate
files in `FloatingLyrics\_internal\PySide6\` and can be replaced by the user with compatible (including modified)
versions. Complete source code is available from the links above. See `licenses/LGPL-3.0.txt` and `licenses/GPL-3.0.txt`.

為了縮小檔案，打包時移除了本程式用不到的 Qt 模組（例如 OpenGL、QML、PDF、網路），未修改任何 Qt 或 PySide6 的程式碼。
Unused Qt modules (e.g. OpenGL, QML, PDF, Network) are removed from the package to reduce size; no Qt or PySide6 code is modified.

## 執行時才下載、不隨程式散布 / Downloaded at runtime (not distributed)

| 元件 Component | 授權 License | 說明 |
|---|---|---|
| UniDic（unidic-lite 1.0.8） | BSD-3-Clause / GPL-2.0 / LGPL-2.1 三重授權 | 第一次需要羅馬拼音時，從 PyPI 下載到使用者的 `%APPDATA%\FloatingLyrics`，並驗證 SHA-256 |

## 線上服務 / Online services

- 歌詞資料來自 [LRCLIB](https://lrclib.net)（社群維護的歌詞資料庫），於執行時查詢，本程式不散布任何歌詞。
  歌詞的著作權屬於各詞曲作者及權利人。
- Lyrics are fetched at runtime from [LRCLIB](https://lrclib.net), a community-maintained database. This program does not
  distribute any lyrics; lyrics remain the property of their respective rights holders.
