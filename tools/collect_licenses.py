"""
tools/collect_licenses.py — 打包時收集各套件自帶的授權檔，放進發布的 zip

用法（GitHub Actions 自動執行）：
    python tools/collect_licenses.py dist/FloatingLyrics/licenses

會收集：
  1. 本程式的 LICENSE、THIRD_PARTY_NOTICES.md
  2. repo 內 licenses/ 資料夾（LGPL-3.0、GPL-3.0 全文）
  3. 各打包套件安裝時附的授權檔（dist-info 裡的 LICENSE / COPYING / NOTICE 等）
  4. Python 本身的 LICENSE.txt（含 OpenSSL、libffi 等附帶元件的授權）
"""

from __future__ import annotations

import importlib.metadata as md
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 打包進 zip 的套件（與 THIRD_PARTY_NOTICES.md 對應）
PACKAGES = [
    "PySide6_Essentials", "shiboken6", "pyinstaller",
    "winrt-runtime", "winrt-Windows.Foundation", "winrt-Windows.Foundation.Collections",
    "winrt-Windows.Media.Control", "winrt-Windows.Storage.Streams",
    "requests", "urllib3", "certifi", "idna", "charset-normalizer",
    "PyYAML", "cutlet", "fugashi", "jaconv", "mojimoji", "typing-extensions",
]
_LICENSE_FILE = re.compile(r"(LICEN[CS]E|COPYING|NOTICE|AUTHORS)", re.I)


def main(out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "LICENSE", out / "FloatingLyrics-LICENSE.txt")
    shutil.copy(ROOT / "THIRD_PARTY_NOTICES.md", out / "THIRD_PARTY_NOTICES.md")
    for f in (ROOT / "licenses").glob("*.txt"):
        shutil.copy(f, out / f.name)

    missing = []
    for name in PACKAGES:
        try:
            dist = md.distribution(name)
        except md.PackageNotFoundError:
            missing.append(name)
            continue
        found = False
        for f in dist.files or []:
            if _LICENSE_FILE.search(f.name) and not f.name.endswith((".py", ".pyc", ".dll", ".so", ".pyd")):
                src = Path(dist.locate_file(f))
                if src.is_file():
                    shutil.copy(src, out / f"{dist.metadata['Name']}-{dist.version}-{f.name}")
                    found = True
        if not found:
            # 套件沒附授權檔（例如 PySide6）：記下中繼資料中的授權名稱，全文見 licenses/ 內的 LGPL/GPL
            lic = dist.metadata.get("License-Expression") or dist.metadata.get("License") or "見 THIRD_PARTY_NOTICES.md"
            (out / f"{dist.metadata['Name']}-{dist.version}-LICENSE-INFO.txt").write_text(
                f"{dist.metadata['Name']} {dist.version}\nLicense: {lic.splitlines()[0] if lic else ''}\n"
                f"Home: {dist.metadata.get('Home-page') or ''}\n", encoding="utf-8")

    py_license = Path(sys.base_prefix) / "LICENSE.txt"
    if py_license.is_file():
        shutil.copy(py_license, out / "Python-LICENSE.txt")
    else:
        missing.append("Python LICENSE.txt")

    print(f"已收集 {len(list(out.iterdir()))} 個授權檔到 {out}")
    if missing:
        print("找不到：", ", ".join(missing))
    # 只要有套件找不到就視為失敗，避免漏附授權
    return 1 if missing and sys.platform == "win32" else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1] if len(sys.argv) > 1 else "dist/FloatingLyrics/licenses")))
