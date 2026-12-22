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
