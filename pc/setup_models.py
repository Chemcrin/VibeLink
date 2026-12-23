"""Fetch only the two SenseVoice files, verify their hashes, then install locally."""

import argparse
import hashlib
import shutil
import urllib.request
from pathlib import Path

MODELS = Path(__file__).resolve().parent / "models"
REPO = "csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17"
FILES = {
    "model.int8.onnx": "c71f0ce00bec95b07744e116345e33d8cbbe08cef896382cf907bf4b51a2cd51",
    "tokens.txt": "f449eb28dc567533d7fa59be34e2abca8784f771850c78a47fb731a31429a1dc",
}


def valid(path, expected):
    if not path.is_file():
        return False
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest() == expected


def setup(mirror=False):
    host = "https://hf-mirror.com" if mirror else "https://huggingface.co"
    MODELS.mkdir(exist_ok=True)
    for name, digest in FILES.items():
        target = MODELS / name
        if not valid(target, digest):
            print("下载", name, flush=True)
            temp = target.with_suffix(".part")
            try:
                url = f"{host}/{REPO}/resolve/main/{name}"
                with urllib.request.urlopen(url, timeout=100) as src, temp.open("wb") as out:
                    shutil.copyfileobj(src, out)
                if not valid(temp, digest):
                    raise ValueError("模型文件校验失败")
                temp.replace(target)
            finally:
                temp.unlink(missing_ok=True)
        print(name, "已校验")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--mirror", action="store_true", help="改从 hf-mirror.com 下载")
    setup(cli.parse_args().mirror)
