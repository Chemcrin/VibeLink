"""Install a pinned official SayHand release beside VibeLink. No credentials or execution."""

import hashlib
import shutil
import tempfile
import zipfile
from pathlib import Path
from urllib.request import urlopen

HOME = Path(__file__).resolve().parents[1] / "extensions" / "SayHand"
VERSION = "0.2.0"
PACKAGE = f"sayhand-{VERSION}-windows-x64"
URL = f"https://github.com/Lenfaa/sayhand/releases/download/v{VERSION}/{PACKAGE}.zip"
DIGEST = "59c0d8221025fcfe705906bcbf576a2aae2188c1fdfe162b82bfef6231e2258c"
BINARY = "42dbc01da16cda7bfb009e0542e93ee1f1c193ba7706d91eb0c9c966bf0f7645"
FILES = ("sayhand.exe", "sayhand.com", "LICENSE", "THIRD-PARTY-LICENSES.txt",
         "README.md", "README.zh-CN.md", ".env.example")


def installed(home=HOME):
    return all((home / name).is_file() for name in FILES)


def verify(home=HOME):
    if not installed(home):
        raise ValueError("请先在电脑端部署 SayHand")
    with (home / "sayhand.exe").open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != BINARY:
            raise ValueError("SayHand 程序校验失败，请备份并移走原目录后重新部署")


def install(home=HOME, progress=print):
    if home.exists():
        if installed(home):
            verify(home)
            return home
        raise ValueError(f"目录已有其他文件，请先备份并移走该目录：{home}")
    home.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=home.parent) as tmp:
        archive = Path(tmp) / "release.zip"
        progress("正在连接 GitHub…")
        with urlopen(URL, timeout=30) as response, archive.open("wb") as stream:
            if not response.geturl().startswith("https://"):
                raise ValueError("下载地址异常，已停止")
            while block := response.read(256 * 1024):
                stream.write(block)
                if stream.tell() > 16 * 1024 * 1024:
                    raise ValueError("安装包大小异常")
                progress(f"正在下载 SayHand · {stream.tell() / 1048576:.1f} MB")
        progress("正在校验并解压…")
        with archive.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != DIGEST:
                raise ValueError("安装包校验失败，请检查网络后重试")
        stage = Path(tmp) / "SayHand"
        stage.mkdir()
        with zipfile.ZipFile(archive) as z:
            for name in FILES:
                with z.open(f"{PACKAGE}/{name}") as src, (stage / name).open("xb") as dst:
                    shutil.copyfileobj(src, dst)
        verify(stage)
        stage.rename(home)
    return home


if __name__ == "__main__":
    print("SayHand 已部署至", install())
