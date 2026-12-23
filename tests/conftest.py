"""
測試共用設定：
- Qt 用 offscreen 模式（不需要螢幕，GitHub Actions 上也能跑）
- 設定、快取、記錄檔都導到暫存資料夾，絕不碰使用者真正的資料
- 完全不連網：會連網的地方都用假資料代替
"""
import os
import sys
import tempfile

_TMP = tempfile.mkdtemp(prefix="floatinglyrics-test-")
for var in ("APPDATA", "LOCALAPPDATA", "HOME", "XDG_CONFIG_HOME"):
    os.environ[var] = _TMP
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """任何測試意外連網都直接失敗"""
    import requests

    def blocked(*a, **k):
        raise AssertionError("測試不可以連網")
    monkeypatch.setattr(requests.Session, "request", blocked)


# ---------------------------------------------------------------- 結束時的清理
# Windows 上若讓 Python 在結束時自己回收殘留的 Qt 視窗 / 系統匣圖示，回收順序不固定，
# 偶爾會在 Qt 的 C++ 解構階段當掉（測試早已全部跑完，但程序回傳錯誤碼）。
# 所以結束前主動關掉並刪除所有視窗，最後用 pytest 的實際結果直接結束程序。
_exit_status = 0


def pytest_sessionfinish(session, exitstatus):
    global _exit_status
    _exit_status = int(exitstatus)
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication, QSystemTrayIcon
    app = QApplication.instance()
    if app is None:
        return
    for tray in app.findChildren(QSystemTrayIcon):
        tray.hide()
    for w in app.topLevelWidgets():
        for tray in w.findChildren(QSystemTrayIcon):
            tray.hide()
        w.close()
        w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    app.processEvents()


@pytest.hookimpl(trylast=True)
def pytest_unconfigure(config):
    import logging
    logging.shutdown()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_exit_status)
