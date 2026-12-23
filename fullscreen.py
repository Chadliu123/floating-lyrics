"""
偵測「其他程式全螢幕」（遊戲、影片、簡報），讓歌詞視窗自動隱藏

判斷規則（is_fullscreen，純邏輯，任何平台都能測試）：
  - 最前面的視窗不是本程式自己、不是桌面或工作列、看得見、沒有縮小
  - 和歌詞視窗在同一個螢幕（雙螢幕時，另一個螢幕全螢幕不影響）
  - 視窗範圍蓋滿整個螢幕
  - 有標題列的「最大化」視窗不算：工作列設成自動隱藏時，一般最大化視窗也會蓋滿螢幕
query_foreground() 用 Win32 API 讀出最前面視窗的資訊；非 Windows 一律回傳 None。
"""
from __future__ import annotations

import sys
from dataclasses import dataclass

# 桌面、工作列、開始功能表等系統殼層的視窗類別，不算全螢幕程式
SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
                 "Windows.UI.Core.CoreWindow", "XamlExplorerHostIslandWindow"}
WS_CAPTION = 0x00C00000


@dataclass
class Foreground:
    pid: int
    cls: str
    rect: tuple[int, int, int, int]          # 視窗範圍 (左, 上, 右, 下)
    monitor: int                              # 所在螢幕的代號
    monitor_rect: tuple[int, int, int, int]   # 該螢幕的完整範圍
    visible: bool = True
    iconic: bool = False                      # 縮小到工作列
    zoomed: bool = False                      # 最大化
    style: int = 0


def is_fullscreen(fg: Foreground | None, own_pid: int, own_monitor: int | None) -> bool:
    if fg is None or fg.pid == own_pid or fg.cls in SHELL_CLASSES:
        return False
    if not fg.visible or fg.iconic:
        return False
    if own_monitor is not None and fg.monitor != own_monitor:
        return False
    if fg.zoomed and fg.style & WS_CAPTION:
        return False
    l, t, r, b = fg.rect
    ml, mt, mr, mb = fg.monitor_rect
    return l <= ml and t <= mt and r >= mr and b >= mb


# ---------------------------------------------------------------------------
# Win32
# ---------------------------------------------------------------------------
_api = None


def _win32():
    global _api
    if _api is None:
        import ctypes
        from ctypes import wintypes as W

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", W.DWORD), ("rcMonitor", W.RECT), ("rcWork", W.RECT), ("dwFlags", W.DWORD)]

        u = ctypes.WinDLL("user32", use_last_error=True)
        H = ctypes.c_void_p
        for name, args, res in (
                ("GetForegroundWindow", [], H),
                ("GetWindowThreadProcessId", [H, ctypes.POINTER(W.DWORD)], W.DWORD),
                ("GetClassNameW", [H, W.LPWSTR, ctypes.c_int], ctypes.c_int),
                ("IsWindowVisible", [H], W.BOOL),
                ("IsIconic", [H], W.BOOL),
                ("IsZoomed", [H], W.BOOL),
                ("GetWindowRect", [H, ctypes.POINTER(W.RECT)], W.BOOL),
                ("MonitorFromWindow", [H, W.DWORD], H),
                ("GetMonitorInfoW", [H, ctypes.POINTER(MONITORINFO)], W.BOOL),
                ("GetWindowLongW", [H, ctypes.c_int], ctypes.c_long)):
            f = getattr(u, name)
            f.argtypes, f.restype = args, res
        _api = (ctypes, W, u, MONITORINFO)
    return _api


def monitor_of(hwnd: int) -> int | None:
    """視窗所在螢幕的代號（隱藏的視窗也可以查）"""
    if sys.platform != "win32":
        return None
    ctypes, W, u, MI = _win32()
    return u.MonitorFromWindow(hwnd, 2) or None          # MONITOR_DEFAULTTONEAREST


def query_foreground() -> Foreground | None:
    if sys.platform != "win32":
        return None
    ctypes, W, u, MI = _win32()
    hwnd = u.GetForegroundWindow()
    if not hwnd:
        return None
    pid = W.DWORD()
    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    buf = ctypes.create_unicode_buffer(256)
    u.GetClassNameW(hwnd, buf, 256)
    rc = W.RECT()
    if not u.GetWindowRect(hwnd, ctypes.byref(rc)):
        return None
    mon = u.MonitorFromWindow(hwnd, 2)
    mi = MI()
    mi.cbSize = ctypes.sizeof(MI)
    if not mon or not u.GetMonitorInfoW(mon, ctypes.byref(mi)):
        return None
    m = mi.rcMonitor
    return Foreground(pid=pid.value, cls=buf.value, rect=(rc.left, rc.top, rc.right, rc.bottom),
                      monitor=mon, monitor_rect=(m.left, m.top, m.right, m.bottom),
                      visible=bool(u.IsWindowVisible(hwnd)), iconic=bool(u.IsIconic(hwnd)),
                      zoomed=bool(u.IsZoomed(hwnd)), style=u.GetWindowLongW(hwnd, -16) & 0xFFFFFFFF)
