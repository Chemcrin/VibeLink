# -*- coding: utf-8 -*-
"""创建「声桥社区版」桌面 / 开始菜单快捷方式。
快捷方式目标：.venv\\Scripts\\pythonw.exe -B -X utf8 pc\\desktop_launch.py（无窗口启动电脑端）。
用法：.venv\\Scripts\\python.exe tools\\make_shortcut.py
"""

import os
import sys

import win32com.client

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PYW = os.path.join(ROOT, ".venv", "Scripts", "pythonw.exe")
LAUNCHER = os.path.join(ROOT, "pc", "desktop_launch.py")
ICON = os.path.join(ROOT, "VibeLink.ico")


def main():
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    programs = os.path.join(os.environ["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs")
    targets = [
        os.path.join(desktop, "声桥社区版.lnk"),
        os.path.join(programs, "声桥社区版.lnk"),
    ]
    shell = win32com.client.Dispatch("WScript.Shell")
    for target in targets:
        lnk = shell.CreateShortcut(target)
        lnk.TargetPath = PYW
        lnk.Arguments = '-B -X utf8 "' + LAUNCHER + '"'
        lnk.WorkingDirectory = ROOT
        lnk.IconLocation = ICON + ",0"
        lnk.Description = "声桥社区版 - 局域网模式启动"
        lnk.WindowStyle = 1
        lnk.Save()
        chk = shell.CreateShortcut(target)
        print("OK:", target)
        print("    ->", chk.TargetPath, chk.Arguments)
        print("    icon:", chk.IconLocation)


if __name__ == "__main__":
    sys.exit(main())
