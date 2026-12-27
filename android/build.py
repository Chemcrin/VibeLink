"""Build with JDK 17+ and standard Android SDK 35. python build.py [sdk] [build_directory]"""

import hashlib
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.request import urlretrieve

src = Path(__file__).resolve().parent
sdk = Path(sys.argv[1] if len(sys.argv) > 1 else os.environ["ANDROID_HOME"]).resolve()
out = Path(sys.argv[2] if len(sys.argv) > 2 else src / "build").resolve()
out.mkdir(parents=True, exist_ok=True)
bt = sdk / "build-tools/35.0.0"
if not bt.is_dir():
    bt = sdk / "android-15"
suffix = ".exe" if os.name == "nt" else ""
platform = sdk / "platforms/android-35/android.jar"
if not platform.is_file():
    platform = sdk / "android-35/android.jar"
zx = out / "zxing.jar"
if not zx.is_file():
    urlretrieve("https://repo.maven.apache.org/maven2/com/google/zxing/core/3.5.3/core-3.5.3.jar", zx)
if (
    hashlib.sha256(zx.read_bytes()).hexdigest()
    != "8d8064c1636fdaef7189dd9055c7d59950a8940a12f2293956446ec3c109fd82"
):
    raise ValueError("ZXing 校验失败")


def run(*args):
    subprocess.run(list(map(str, args)), check=True, cwd=temp)


def d8(*args):
    run("java", "-cp", bt / "lib/d8.jar", "com.android.tools.r8.D8", *args)


key = out / "signing.p12"
pwd = out / "signing.pass"
with tempfile.TemporaryDirectory(dir=out) as tmp:
    temp = Path(tmp)
    if not key.exists():
        pwd.write_text(secrets.token_urlsafe(32), "ascii")
        run(
            "keytool",
            "-genkeypair",
            "-alias",
            "release",
            "-keyalg",
            "RSA",
            "-keysize",
            3072,
            "-validity",
            9000,
            "-dname",
            "CN=VibeLink Local",
            "-keystore",
            key,
            "-storetype",
            "PKCS12",
            "-storepass:file",
            pwd,
        )
    # Windows aapt2 may misread non-ASCII command-line paths. Use relative resource paths.
    shutil.copytree(src / "res", temp / "res")
    shutil.copyfile(src / "AndroidManifest.xml", temp / "AndroidManifest.xml")
    shutil.copyfile(platform, temp / "platform.jar")
    run(bt / ("aapt2" + suffix), "compile", "--dir", "res", "-o", "res.zip")
    run(
        bt / ("aapt2" + suffix),
        "link",
        "-I",
        "platform.jar",
        "--manifest",
        "AndroidManifest.xml",
        "-o",
        "app.apk",
        "res.zip",
    )
    (temp / "classes").mkdir()
    run(
        "javac",
        "-encoding",
        "UTF-8",
        "-source",
        "8",
        "-target",
        "8",
        "-bootclasspath",
        str(bt / "core-lambda-stubs.jar") + os.pathsep + str(platform),
        "-cp",
        zx,
        "-d",
        "classes",
        *list((src / "src").rglob("*.java")),
    )
    run("jar", "cf", "app.jar", "-C", "classes", ".")
    d8("--min-api", 21, "--lib", platform, "--release", "--output", temp, "app.jar", zx)
    with zipfile.ZipFile(temp / "app.apk", "a", zipfile.ZIP_DEFLATED) as z:
        z.write(temp / "classes.dex", "classes.dex")
        z.write(src.parent / "LICENSE", "assets/GPL-3.0.txt")
    run(bt / ("zipalign" + suffix), "-f", "-p", 4, "app.apk", "aligned.apk")
    signer = ["java", "-jar", bt / "lib/apksigner.jar"]
    run(
        *signer,
        "sign",
        "--ks",
        key,
        "--ks-pass",
        "file:" + str(pwd),
        "--out",
        "signed.apk",
        "aligned.apk",
    )
    run(*signer, "verify", "--verbose", "signed.apk")
    shutil.copyfile(temp / "signed.apk", src.parent / "VibeLink.apk")
    print(src.parent / "VibeLink.apk")
