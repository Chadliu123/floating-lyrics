"""
檢查更新與自動更新（只有打包成 exe 的版本才能自動更新）

流程：
  1. check()：讀 GitHub Releases 最新版的資訊（版本號、zip 下載網址、SHA-256）
  2. download()：下載 zip 到暫存資料夾，大小與 SHA-256 都要對才繼續
  3. extract()：安全解壓（擋掉 ../ 之類的路徑），確認有 FloatingLyrics.exe
  4. launch_finisher()：用「新版」exe 加上 --finish-update 參數啟動，然後舊程式結束
  5. finish_update()（在新版 exe 裡執行）：等舊程式結束 → 把新檔案複製到原本的資料夾
     → 從原本的位置重新開啟程式
執行中的 exe 沒辦法覆蓋自己，所以由新版來完成複製；全程用 Python，路徑含中文也沒問題。
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess  # nosec B404 - 只用來啟動我們自己解壓、驗證過的新版 exe
import sys
import time
import zipfile
from urllib.parse import urlparse

import requests

import build_info

REPO = "Chadliu123/floating-lyrics"
API_URL = f"https://api.github.com/repos/{REPO}/releases/tags/latest"
PAGE_URL = f"https://github.com/{REPO}/releases/tag/latest"
ASSET = "FloatingLyrics-windows.zip"
EXE = "FloatingLyrics.exe"
TIMEOUT = 15
MAX_ZIP = 300 * 1024 * 1024          # zip 大小上限（正常約 35 MB）
MAX_UNZIPPED = 800 * 1024 * 1024     # 解壓後總大小上限（防 zip 炸彈）
# 只接受從這些網址下載（GitHub 的下載會轉址到 *.githubusercontent.com）
ALLOWED_HOSTS = {"github.com", "api.github.com", "objects.githubusercontent.com",
                 "release-assets.githubusercontent.com"}


class UpdateError(Exception):
    """給使用者看的錯誤訊息"""


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def install_dir() -> str:
    return os.path.dirname(os.path.abspath(sys.executable))


def staging_dir() -> str:
    """下載與解壓用的暫存資料夾（%LOCALAPPDATA%\\FloatingLyrics\\update）"""
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or os.path.expanduser("~")
    return os.path.join(base, "FloatingLyrics", "update")


def parse_version(v: str) -> tuple[int, ...] | None:
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", v or "")
    return tuple(int(x) for x in m.groups()) if m else None


def is_newer(remote: str, local: str) -> bool:
    r, cur = parse_version(remote), parse_version(local)
    return bool(r and (cur is None or r > cur))


def _check_url(url: str):
    u = urlparse(url)
    if u.scheme != "https" or u.hostname not in ALLOWED_HOSTS:
        raise UpdateError(f"下載網址不在允許清單內：{u.hostname}")


def _session() -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = f"FloatingLyrics/{build_info.VERSION} (+https://github.com/{REPO})"
    return s


# ---------------------------------------------------------------------------
# 1. 檢查
# ---------------------------------------------------------------------------
def check() -> dict:
    """回傳 {"version","url","size","sha256","commit","date","page"}；失敗丟出 UpdateError"""
    try:
        r = _session().get(API_URL, timeout=TIMEOUT,
                           headers={"Accept": "application/vnd.github+json"})
    except requests.RequestException as e:
        raise UpdateError(f"連不上 GitHub（{e.__class__.__name__}），請檢查網路") from e
    if r.status_code == 404:
        raise UpdateError("GitHub 上暫時找不到發布的版本（可能正在發布新版），請稍後再試")
    if r.status_code == 403:
        raise UpdateError("GitHub 暫時限制查詢次數，請過一陣子再試")
    if r.status_code != 200 or len(r.content) > 1024 * 1024:
        raise UpdateError(f"GitHub 回應異常（HTTP {r.status_code}）")
    try:
        d = r.json()
    except ValueError as e:
        raise UpdateError("GitHub 回應格式錯誤") from e
    version = parse_version(d.get("name") or "") or parse_version(d.get("body") or "")
    asset = next((a for a in d.get("assets") or [] if a.get("name") == ASSET), None)
    if not version or not asset:
        raise UpdateError("最新版的發布資訊不完整（可能正在發布新版），請稍後再試")
    # SHA-256：GitHub 提供的 digest 優先，否則讀發布說明裡的值
    sha = ""
    dg = asset.get("digest") or ""
    if dg.startswith("sha256:"):
        sha = dg[7:].lower()
    else:
        m = re.search(r"\b([0-9a-fA-F]{64})\b", d.get("body") or "")
        sha = m.group(1).lower() if m else ""
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise UpdateError("找不到最新版的 SHA-256 校驗值，為了安全不自動更新")
    url = asset.get("browser_download_url") or ""
    _check_url(url)
    cm = re.search(r"commit ([0-9a-f]{7,40})", d.get("body") or "")
    return {"version": ".".join(map(str, version)), "url": url, "size": int(asset.get("size") or 0),
            "sha256": sha, "commit": cm.group(1)[:7] if cm else "",
            "date": (d.get("published_at") or "")[:10], "page": d.get("html_url") or PAGE_URL}


# ---------------------------------------------------------------------------
# 2. 下載 + 3. 解壓
# ---------------------------------------------------------------------------
def download(info: dict, progress=lambda done, total: None, cancelled=lambda: False) -> str:
    """下載到暫存資料夾並驗證 SHA-256，回傳 zip 路徑"""
    if info["size"] > MAX_ZIP:
        raise UpdateError("更新檔大小異常，已取消")
    os.makedirs(staging_dir(), exist_ok=True)
    path = os.path.join(staging_dir(), ASSET)
    h, done = hashlib.sha256(), 0
    try:
        with _session().get(info["url"], timeout=TIMEOUT, stream=True) as r:
            _check_url(r.url)                       # 轉址後的網址也要在允許清單內
            r.raise_for_status()
            total = int(r.headers.get("Content-Length") or info["size"] or 0)
            with open(path, "wb") as f:
                for chunk in r.iter_content(256 * 1024):
                    if cancelled():
                        raise UpdateError("已取消下載")
                    done += len(chunk)
                    if done > MAX_ZIP:
                        raise UpdateError("更新檔大小異常，已取消")
                    h.update(chunk)
                    f.write(chunk)
                    progress(done, total)
    except requests.RequestException as e:
        raise UpdateError(f"下載失敗（{e.__class__.__name__}），請稍後再試") from e
    if h.hexdigest() != info["sha256"]:
        os.remove(path)
        raise UpdateError("下載的檔案校驗值不符（可能下載不完整或被竄改），已刪除，請稍後再試")
    return path


def extract(zip_path: str) -> str:
    """安全解壓，回傳新版資料夾路徑（裡面有 FloatingLyrics.exe）"""
    dest = os.path.join(staging_dir(), "new")
    shutil.rmtree(dest, ignore_errors=True)
    os.makedirs(dest)
    root = os.path.realpath(dest)
    try:
        with zipfile.ZipFile(zip_path) as z:
            infos = z.infolist()
            if sum(i.file_size for i in infos) > MAX_UNZIPPED:
                raise UpdateError("更新檔解壓後大小異常，已取消")
            for i in infos:
                name = i.filename.replace("\\", "/")
                target = os.path.realpath(os.path.join(dest, name))
                if name.startswith("/") or ".." in name.split("/") or \
                        os.path.commonpath([root, target]) != root:
                    raise UpdateError(f"更新檔含有不安全的路徑：{i.filename}")
            z.extractall(dest)
    except zipfile.BadZipFile as e:
        raise UpdateError("更新檔不是有效的 zip") from e
    # zip 裡是 FloatingLyrics\ 資料夾；找出 exe 所在的那層
    for cand in (os.path.join(dest, "FloatingLyrics"), dest):
        if os.path.isfile(os.path.join(cand, EXE)):
            return cand
    raise UpdateError(f"更新檔裡找不到 {EXE}")


def can_write(folder: str) -> bool:
    """程式資料夾能不能寫入（放在 Program Files 之類的地方就不行）"""
    probe = os.path.join(folder, ".update-write-test")
    try:
        with open(probe, "w") as f:
            f.write("x")
        os.remove(probe)
        return True
    except OSError:
        return False


# ---------------------------------------------------------------------------
# 4. 交給新版完成
# ---------------------------------------------------------------------------
def launch_finisher(new_dir: str):
    """啟動新版 exe 完成更新；呼叫後舊程式要立刻結束"""
    exe = os.path.join(new_dir, EXE)
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([exe, "--finish-update", install_dir(), str(os.getpid())],  # nosec B603
                     cwd=new_dir, creationflags=flags, close_fds=True)


# ---------------------------------------------------------------------------
# 5. 在新版 exe 裡執行：複製檔案並重新開啟
# ---------------------------------------------------------------------------
def _wait_pid(pid: int, timeout: float = 30.0):
    if sys.platform != "win32":
        return
    import ctypes
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = ctypes.c_void_p
    h = k32.OpenProcess(0x00100000, False, pid)        # SYNCHRONIZE
    if h:
        k32.WaitForSingleObject(ctypes.c_void_p(h), int(timeout * 1000))
        k32.CloseHandle(ctypes.c_void_p(h))


def _copy_retry(src: str, dst: str, tries: int = 20):
    """覆蓋單一檔案；剛結束的程式可能還鎖著檔案，失敗就等一下再試"""
    for n in range(tries):
        try:
            tmp = dst + ".new"
            shutil.copy2(src, tmp)
            os.replace(tmp, dst)
            return
        except OSError:
            if n == tries - 1:
                raise
            time.sleep(0.5)


def install_files(new_dir: str, target: str):
    """把新版檔案複製到 target。_internal 整個換新（避免留下舊版的元件），其餘檔案逐一覆蓋；
    使用者自己放在資料夾裡的其他檔案不會被刪除。"""
    if not os.path.isfile(os.path.join(target, EXE)):
        raise UpdateError(f"目標資料夾不是懸浮歌詞的安裝位置：{target}")
    old_internal = os.path.join(target, "_internal")
    backup = os.path.join(target, "_internal.old")
    shutil.rmtree(backup, ignore_errors=True)
    if os.path.isdir(old_internal) and os.path.isdir(os.path.join(new_dir, "_internal")):
        for n in range(20):
            try:
                os.rename(old_internal, backup)
                break
            except OSError:
                time.sleep(0.5)            # 還被鎖著；20 次都失敗就改成逐檔覆蓋
    try:
        for dirpath, _dirs, files in os.walk(new_dir):
            rel = os.path.relpath(dirpath, new_dir)
            out = os.path.join(target, rel) if rel != "." else target
            os.makedirs(out, exist_ok=True)
            for name in files:
                _copy_retry(os.path.join(dirpath, name), os.path.join(out, name))
    except OSError:
        # 複製到一半失敗：把舊的 _internal 放回去，至少舊版還能用
        if os.path.isdir(backup):
            shutil.rmtree(old_internal, ignore_errors=True)
            try:
                os.rename(backup, old_internal)
            except OSError:
                pass
        raise
    shutil.rmtree(backup, ignore_errors=True)


def finish_update(target: str, pid: int) -> int:
    """--finish-update 模式的進入點（由新版 exe 執行）"""
    new_dir = install_dir()
    _wait_pid(pid)
    try:
        install_files(new_dir, target)
    except (OSError, UpdateError) as e:
        _message(f"更新失敗：{e}\n\n可以到下面的網址手動下載新版：\n{PAGE_URL}")
        exe = os.path.join(target, EXE)     # 盡量把原本的程式開回來
        if os.path.isfile(exe):
            subprocess.Popen([exe], cwd=target, close_fds=True)  # nosec B603
        return 1
    subprocess.Popen([os.path.join(target, EXE), "--updated", build_info.VERSION],  # nosec B603
                     cwd=target, close_fds=True)
    return 0


def cleanup():
    """正常啟動後清掉上次更新留下的暫存檔（不是從暫存資料夾執行時才清）"""
    try:
        if os.path.commonpath([os.path.realpath(install_dir()),
                               os.path.realpath(staging_dir())]) == os.path.realpath(staging_dir()):
            return
    except ValueError:      # 不同磁碟機，一定不是從暫存資料夾執行
        pass
    shutil.rmtree(staging_dir(), ignore_errors=True)
    shutil.rmtree(os.path.join(install_dir(), "_internal.old"), ignore_errors=True)


def _message(text: str):
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "懸浮歌詞", 0x30)
    else:
        print(text)
