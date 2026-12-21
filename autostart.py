"""
開機自動啟動（Windows）

做法：在「目前使用者」的登錄機碼
  HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run
寫入一筆 FloatingLyrics = "程式路徑"。這是 Windows 標準做法，不需要系統管理員權限，
也會出現在「設定 → 應用程式 → 啟動」與工作管理員的「啟動應用程式」清單裡。

Windows 的啟動清單可以把它「停用」（記在 StartupApproved\\Run），
所以判斷是否開啟時兩邊都要看；從本程式開啟時會一併解除停用。
"""
from __future__ import annotations

import os
import sys

NAME = "FloatingLyrics"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"

try:
    import winreg
except ImportError:          # 非 Windows（開發測試用）
    winreg = None


def supported() -> bool:
    return winreg is not None


def command() -> str:
    """開機時要執行的指令：exe 版直接執行 exe；原始碼版用 pythonw（不開黑色視窗）執行 main.py"""
    if getattr(sys, "frozen", False):
        return f'"{os.path.abspath(sys.executable)}"'
    py = os.path.abspath(sys.executable)
    pyw = os.path.join(os.path.dirname(py), "pythonw.exe")
    if os.path.exists(pyw):
        py = pyw
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "main.py")
    return f'"{py}" "{script}"'


def _read(key_path: str):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as k:
            return winreg.QueryValueEx(k, NAME)[0]
    except OSError:
        return None


def registered_command() -> str | None:
    """登錄檔裡目前記的指令（沒有則 None）"""
    if not supported():
        return None
    v = _read(RUN_KEY)
    return v if isinstance(v, str) else None


def disabled_by_windows() -> bool:
    """使用者是否在 Windows 的啟動應用程式清單裡把它關掉了（第一個位元組 奇數 = 停用）"""
    if not supported():
        return False
    v = _read(APPROVED_KEY)
    return isinstance(v, bytes) and len(v) > 0 and v[0] % 2 == 1


def is_enabled() -> bool:
    return registered_command() is not None and not disabled_by_windows()


def set_enabled(on: bool):
    """開啟 / 關閉開機自動啟動；失敗會丟出 OSError"""
    if not supported():
        raise OSError("只支援 Windows")
    if on:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, command())
    else:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, NAME)
        except FileNotFoundError:
            pass
    # 不論開或關，都清掉 Windows 的「停用」標記，讓本程式的選項說了算
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED_KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, NAME)
    except FileNotFoundError:
        pass


def refresh_path():
    """
    已開啟自動啟動、但程式被搬到別的資料夾（或換了新版解壓位置）時，
    更新登錄檔裡的路徑，免得開機時找不到程式。
    """
    cur = registered_command()
    if cur is not None and cur != command():
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, command())
