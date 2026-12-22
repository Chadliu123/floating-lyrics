import hashlib
import io
import json
import os
import zipfile
from urllib.parse import urlparse

import pytest
import requests

import updater as U

URL = "https://github.com/Chadliu123/floating-lyrics/releases/download/latest/FloatingLyrics-windows.zip"


def make_zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return buf.getvalue()


GOOD = make_zip({"FloatingLyrics/FloatingLyrics.exe": "NEW", "FloatingLyrics/_internal/new.dll": "N"})


class Resp:
    def __init__(self, code=200, body=b"", url=URL):
        self.status_code, self.content, self.url = code, body, url
        self.headers = {"Content-Length": str(len(body))}

    def json(self):
        return json.loads(self.content)

    def iter_content(self, n):
        for i in range(0, len(self.content), n):
            yield self.content[i:i + n]

    def raise_for_status(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


def release(data=GOOD, **over):
    d = {"name": "懸浮歌詞 v1.1.42", "published_at": "2026-12-21T00:00:00Z", "html_url": U.PAGE_URL,
         "body": f"版本 v1.1.42（commit abcdef1234）\n`{hashlib.sha256(data).hexdigest()}`",
         "assets": [{"name": U.ASSET, "size": len(data), "browser_download_url": URL}]}
    d.update(over)
    return d


@pytest.fixture
def fake_github(monkeypatch):
    state = {"api": Resp(200, json.dumps(release()).encode()), "dl": Resp(200, GOOD)}
    # 假的 GitHub：依網址的主機名稱分辨「查詢版本」和「下載檔案」
    monkeypatch.setattr(requests.Session, "get",
                        lambda self, url, **k: state["api"] if urlparse(url).hostname == "api.github.com"
                        else state["dl"])
    return state


def test_versions():
    assert U.is_newer("1.1.42", "1.1.41") and not U.is_newer("1.1.42", "1.1.42")
    assert U.is_newer("1.2.0", "1.1.99") and U.is_newer("1.1.1", "dev")
    assert not U.is_newer("garbage", "1.1.1")


def test_check_and_download(fake_github):
    info = U.check()
    assert info["version"] == "1.1.42" and info["commit"] == "abcdef1"
    new_dir = U.extract(U.download(info))
    assert sorted(os.listdir(new_dir)) == ["FloatingLyrics.exe", "_internal"]


def test_digest_preferred(fake_github):
    sha = hashlib.sha256(GOOD).hexdigest()
    rel = release(body="", assets=[{"name": U.ASSET, "size": len(GOOD), "browser_download_url": URL,
                                    "digest": "sha256:" + sha}])
    fake_github["api"] = Resp(200, json.dumps(rel).encode())
    assert U.check()["sha256"] == sha


@pytest.mark.parametrize("rel, msg", [
    (release(body="沒有校驗值"), "SHA-256"),
    (release(name="最新版", body="`" + "a" * 64 + "`"), "不完整"),   # 標題和說明都沒有版本號
    (release(assets=[]), "不完整"),
    (release(assets=[{"name": U.ASSET, "size": 1, "browser_download_url": "https://evil.example.com/x"}]), "允許"),
])
def test_check_rejects(fake_github, rel, msg):
    fake_github["api"] = Resp(200, json.dumps(rel).encode())
    with pytest.raises(U.UpdateError, match=msg):
        U.check()


@pytest.mark.parametrize("code, msg", [(404, "找不到"), (403, "限制"), (500, "異常")])
def test_check_http_errors(fake_github, code, msg):
    fake_github["api"] = Resp(code)
    with pytest.raises(U.UpdateError, match=msg):
        U.check()


@pytest.mark.parametrize("url", [
    "https://github.com.evil.example.com/x.zip",       # 主機名稱只是「開頭像」github.com
    "https://evil.example.com/github.com/x.zip",       # github.com 出現在路徑裡
    "https://evil.example.com/?u=https://github.com/",  # github.com 出現在參數裡
    "https://github.com@evil.example.com/x.zip",       # 帳號欄位偽裝
    "http://github.com/x.zip",                          # 不是 HTTPS
])
def test_check_url_rejects_lookalikes(url):
    with pytest.raises(U.UpdateError, match="允許"):
        U._check_url(url)


def test_check_url_accepts_github():
    U._check_url("https://github.com/Chadliu123/floating-lyrics/releases/download/latest/a.zip")
    U._check_url("https://release-assets.githubusercontent.com/x")


def test_download_tampered(fake_github):
    info = U.check()
    fake_github["dl"] = Resp(200, GOOD + b"x")
    with pytest.raises(U.UpdateError, match="校驗值不符"):
        U.download(info)


def test_download_bad_redirect(fake_github):
    info = U.check()
    fake_github["dl"] = Resp(200, GOOD, url="https://evil.example.com/a.zip")
    with pytest.raises(U.UpdateError, match="允許"):
        U.download(info)


def test_download_cancel(fake_github):
    with pytest.raises(U.UpdateError, match="取消"):
        U.download(U.check(), cancelled=lambda: True)


@pytest.mark.parametrize("entries", [
    {"FloatingLyrics/../../evil.txt": "x", "FloatingLyrics/FloatingLyrics.exe": "e"},
    {"/abs.txt": "x"},
    {"FloatingLyrics/readme.txt": "沒有 exe"},
])
def test_extract_rejects(entries):
    os.makedirs(U.staging_dir(), exist_ok=True)
    p = os.path.join(U.staging_dir(), "t.zip")
    with open(p, "wb") as f:
        f.write(make_zip(entries))
    with pytest.raises(U.UpdateError):
        U.extract(p)


def test_install_files_replaces_internal_keeps_user_files(tmp_path):
    new, target = tmp_path / "new", tmp_path / "我的程式"
    (new / "_internal").mkdir(parents=True)
    (new / "FloatingLyrics.exe").write_text("NEW")
    (new / "_internal" / "new.dll").write_text("N")
    (target / "_internal").mkdir(parents=True)
    (target / "FloatingLyrics.exe").write_text("OLD")
    (target / "_internal" / "old.dll").write_text("O")
    (target / "我的筆記.txt").write_text("keep", encoding="utf-8")
    U.install_files(str(new), str(target))
    assert (target / "FloatingLyrics.exe").read_text() == "NEW"
    assert (target / "_internal" / "new.dll").exists()
    assert not (target / "_internal" / "old.dll").exists()       # 舊元件整個換掉
    assert (target / "我的筆記.txt").read_text(encoding="utf-8") == "keep"
    assert not (target / "_internal.old").exists()


def test_install_files_refuses_unknown_target(tmp_path):
    (tmp_path / "new").mkdir()
    with pytest.raises(U.UpdateError, match="安裝位置"):
        U.install_files(str(tmp_path / "new"), str(tmp_path))
