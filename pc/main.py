import asyncio
import ctypes
import io
import os
import sys
import threading
import secrets
import winreg
import subprocess
import time
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))

import control
import qrcode
from agents import discover
from bridge import APK, DOWNLOAD, STATE, Bridge
from monitor import recent
from PIL import Image, ImageTk

INK = "#152622"
ACCENT = "#B8F56E"
BODY = "#F1F4EF"
GREY = "#627169"
WHITE = "#FFFFFF"
FONT = "Microsoft YaHei UI"


class Panel:
    def __init__(self, win, b, loop):
        self.win, self.b, self.loop = win, b, loop
        win.title("声桥社区版  ·  VibeLink 1.5.0")
        win.configure(bg=BODY)
        win.resizable(False, False)
        self.scale = win.winfo_fpixels("1i") / 96
        if win.winfo_screenheight() / self.scale < 870:
            self.scale = win.winfo_screenheight() / 880
        win.tk.call("tk", "scaling", self.scale * 96 / 72)
        self.code = None
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        header = tk.Frame(win, bg=INK)
        header.pack(fill="x")
        logo = tk.Canvas(header, width=self.u(42), height=self.u(42), highlightthickness=0, bg=INK)
        logo.pack(side="left", padx=(self.u(24), self.u(10)), pady=self.u(19))
        for i, h in enumerate((10, 24, 36, 19, 12)):
            logo.create_line(
                self.u(5 + 8 * i),
                self.u(21 - h / 2),
                self.u(5 + 8 * i),
                self.u(21 + h / 2),
                fill=ACCENT,
                width=self.u(5),
                capstyle="round",
            )
        self.label(header, "声桥", 19, WHITE, True).pack(side="left")
        self.label(header, "   VibeLink   /   电脑端", 10, "#BBCCC4").pack(side="left")
        self.status = self.label(header, "正在启动", 10, ACCENT, True)
        self.status.pack(side="right", padx=self.u(26))
        body = tk.Frame(win, bg=BODY)
        body.pack(fill="x", padx=self.u(23), pady=self.u(16))
        tunnel = b.tunnel()
        self.label(
            body,
            "已启用外网隧道 · 手机和电脑不必在同一网络" if tunnel else "手机和电脑连同一 Wi-Fi",
            13,
            INK,
            True,
        ).pack(anchor="w")
        self.label(
            body,
            f"{b.pc}    /    {(tunnel.replace('https://', '').split('?')[0]) if tunnel else b.ip}"
            f"    ·    {'外网模式' if tunnel else '默认本机转写'}",
            10,
            GREY,
        ).pack(anchor="w", pady=(self.u(3), self.u(14)))
        cards = tk.Frame(body, bg=BODY)
        cards.pack(fill="x")
        for i in range(2):
            f = tk.Frame(cards, bg=WHITE, width=self.u(310), height=self.u(343))
            f.pack(side="left", padx=(0, self.u(12) if not i else 0))
            f.pack_propagate(False)
            self.label(f, ("01    安装手机端", "02    打开声桥配对")[i], 12, INK, True).pack(
                anchor="w", padx=self.u(18), pady=(self.u(13), self.u(2))
            )
            self.label(f, ("用手机浏览器扫码下载 APK", "使用声桥里的「扫码连接电脑」")[i], 9, GREY).pack(
                anchor="w", padx=self.u(18)
            )
            label = self.label(f, "", 13, INK, True)
            label.pack(expand=True)
            hint = self.label(f, "", 9, GREY)
            hint.pack(pady=(0, self.u(12)))
            if i:
                self.pair, self.hint = label, hint
            else:
                self.install, self.install_hint = label, hint
                addr = self.install_addr()
                self.install_shown = addr
                self.set_qr(label, addr)
                hint.config(text=addr)
        row = tk.Frame(body, bg=WHITE)
        row.pack(fill="x", pady=(self.u(12), self.u(10)))
        left = tk.Frame(row, bg=WHITE)
        left.pack(side="left", padx=self.u(16), pady=self.u(12))
        self.label(left, "AI 工作目录", 10, INK, True).pack(anchor="w")
        self.dirname = self.label(left, "", 9, GREY)
        self.dirname.pack(anchor="w")
        self.btn(row, "选择项目", self.choose).pack(side="right", padx=self.u(12))
        self.btn(row, "管理 AI", lambda: control.setup(self)).pack(side="right", padx=self.u(4))
        self.btn(row, "手机会话", lambda: control.show_tasks(self)).pack(side="right", padx=self.u(4))
        foot = tk.Frame(body, bg=BODY)
        foot.pack(fill="x")
        self.activity = self.label(foot, "", 10, INK, True)
        self.activity.pack(side="left")
        self.btn(foot, "重新配对", self.forget).pack(side="right")
        self.btn(foot, "连接帮助", self.help).pack(side="right", padx=self.u(6))
        self.copy = self.btn(foot, "复制配对串", self.copy_pair)
        self.copy.pack(side="right", padx=self.u(4))
        self.follow = self.btn(foot, "桌面任务", self.select_task)
        self.follow.pack(side="right")
        media = tk.Frame(body, bg=BODY)
        media.pack(fill="x", pady=(self.u(8), 0))
        self.preview_button = self.btn(media, "手机画面", self.video)
        self.preview_button.pack(side="left")
        self.btn(media, "文件收件箱", lambda: os.startfile(str(b.inbox.path))).pack(
            side="left", padx=self.u(6)
        )
        self.allow_screen = tk.BooleanVar(value=not b.screen_off.exists())
        tk.Checkbutton(media, text="允许手机看屏", variable=self.allow_screen,
                       command=self.toggle_screen, bg=BODY, fg=INK, font=(FONT, 10)).pack(side="left")
        self.screen_status = self.label(media, "", 9, INK, True)
        self.screen_status.pack(side="left", padx=self.u(5))
        sharing = tk.Frame(body, bg=BODY)
        sharing.pack(fill="x", pady=(self.u(6), 0))
        self.send_file = self.btn(sharing, "发到手机", self.offer_file)
        self.send_file.pack(side="left")
        self.file_hint = self.label(sharing, "", 9, GREY)
        self.file_hint.pack(side="left", padx=self.u(6))
        self.run_key = r"Software\Microsoft\Windows\CurrentVersion\Run"
        self.startup = tk.BooleanVar(value=self.starts_at_login())
        tk.Checkbutton(sharing, text="登录时启动声桥", variable=self.startup,
                       command=self.toggle_startup, bg=BODY, fg=INK, font=(FONT, 10)).pack(side="right")
        self.video_window = None
        found = discover()
        info = "    ·    ".join(
            [
                ("Codex" if k == "gpt" else "DeepSeek") + (" 可用" if v else " 未找到")
                for k, v in found.items()
            ]
        )
        self.label(body, info + "    ·    关闭此窗口会断开手机并停止任务", 9, GREY).pack(
            anchor="w", pady=(self.u(8), 0)
        )
        self.tick()

    def u(self, n):
        return round(self.scale * n)

    def label(self, p, t, sz, c, b=False):
        return tk.Label(
            p, text=t, font=(FONT, sz, "bold" if b else "normal"), fg=c, bg=p["bg"], padx=0, pady=0
        )

    def btn(self, p, t, f):
        return tk.Button(
            p,
            text=t,
            command=f,
            cursor="hand2",
            font=(FONT, 9, "bold"),
            relief="flat",
            bg="#DFE9DC",
            activebackground=ACCENT,
            fg=INK,
            bd=0,
            padx=self.u(11),
            pady=self.u(7),
        )

    def set_qr(self, label, value):
        qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=3, box_size=1)
        qr.add_data(value)
        qr.make()
        im = qr.make_image(fill_color=INK, back_color=WHITE).convert("RGB")
        size = (self.u(228) // im.width) * im.width
        label.image = ImageTk.PhotoImage(im.resize((size, size), Image.Resampling.NEAREST))
        label.config(image=label.image, text="")

    def install_addr(self):
        u = self.b.tunnel()
        if not u:
            return f"http://{self.b.ip}:{DOWNLOAD}/VibeLink.apk"
        base, sep, q = u.partition("?")
        return base + "/VibeLink.apk" + ("?" + q if sep else "")

    def starts_at_login(self):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.run_key) as key:
                return bool(winreg.QueryValueEx(key, "VibeLinkCommunity")[0])
        except OSError:
            return False

    def toggle_startup(self):
        try:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.run_key) as key:
                if self.startup.get():
                    cmd = subprocess.list2cmdline([str(Path(sys.executable).with_name("pythonw.exe")),
                                                  "-B", str(Path(__file__).with_name("desktop_launch.py")),
                                                  "--remote" if self.b.tunnel() else "--lan"])
                    winreg.SetValueEx(key, "VibeLinkCommunity", 0, winreg.REG_SZ, cmd)
                else:
                    winreg.DeleteValue(key, "VibeLinkCommunity")
        except OSError:
            self.startup.set(self.starts_at_login())
            messagebox.showerror("启动设置", "无法修改当前用户的登录启动项")

    def offer_file(self):
        if self.b.offer:
            self.b.offer = None
            return
        if not self.b.cfg.get("digest"):
            return messagebox.showinfo("发到手机", "请先配对手机")
        selected = filedialog.askopenfilename(title="选择发给已配对手机的文件")
        if selected and self.b.cfg.get("digest"):
            path = Path(selected)
            try:
                stat = path.stat()
            except OSError:
                return messagebox.showerror("发到手机", "文件不可用，请重新选择")
            self.b.offer = (path, stat.st_size, stat.st_mtime_ns, secrets.token_urlsafe(18))

    def toggle_screen(self):
        try:
            if self.allow_screen.get():
                self.b.screen_off.unlink(missing_ok=True)
            else:
                self.b.screen_off.touch()
                self.b.screen_last = 0
        except OSError:
            self.allow_screen.set(not self.b.screen_off.exists())
            messagebox.showerror("看屏设置", "无法保存，请检查声桥目录权限")

    def tick(self):
        b = self.b
        offer = b.offer
        self.send_file.config(text="取消分享" if offer else "发到手机")
        self.file_hint.config(text=offer[0].name[:20] if offer else "手机在「文件」中接收")
        addr = self.install_addr()
        if addr != getattr(self, "install_shown", None):
            self.install_shown = addr
            self.set_qr(self.install, addr)
            self.install_hint.config(text=addr)
        paired = bool(b.cfg.get("digest"))
        active = paired and time.monotonic() - b.last < 5
        self.status.config(text="●  手机在线" if active else "○  等待重连" if paired else "○  等待配对")
        if paired:
            self.code = None
            self.pair.config(
                image="",
                text="✓   "
                + b.cfg.get("device", "Android")
                + "\n\n"
                + ("已连接" if active else "已配对"),
            )
            self.hint.config(text="换手机时请在下方点击「重新配对」")
        else:
            if time.monotonic() >= b.expiry:
                b.rotate()
            if self.code != b.qr():
                self.code = b.qr()
                self.set_qr(self.pair, self.code)
            left = int(b.expiry - time.monotonic())
            self.hint.config(text=f"一次有效   ·   {left // 60:02d} 分 {left % 60:02d} 秒后刷新")
        try:
            path = str(b.root())
        except ValueError:
            path = "目录不可用，请重新选择"
        self.dirname.config(text=path if len(path) < 28 else "…" + path[-25:])
        txt = "   /   ".join(
            (k.upper() + " " + a.state()["status"]) for k, a in b.agents.items() if a.job
        )
        self.activity.config(text=(txt or b.last_note)[:16])
        self.copy.config(state="disabled" if paired else "normal")
        self.follow.config(text="正在跟随" if b.feed.path else "桌面任务")
        live = b.inbox.latest() is not None
        self.preview_button.config(
            text="●  画面在线" if live else "手机画面", bg=ACCENT if live else "#DFE9DC"
        )
        watching = paired and self.allow_screen.get() and time.monotonic() - b.screen_last < 4
        self.screen_status.config(text="● 手机正在查看电脑" if watching else "",
                                  bg=ACCENT if watching else BODY)
        self.win.after(650, self.tick)

    def video(self):
        if self.video_window and self.video_window.winfo_exists():
            self.video_window.lift()
            return
        win = self.video_window = tk.Toplevel(self.win)
        win.title("手机实时画面 · 仅本机预览")
        win.geometry(f"{self.u(640)}x{self.u(480)}")
        pane = tk.Label(win, bg=INK, fg=ACCENT, font=(FONT, 12))
        pane.pack(fill="both", expand=True)
        previous = None

        def refresh():
            nonlocal previous
            if not win.winfo_exists():
                return
            raw = self.b.inbox.latest()
            key = (id(raw), pane.winfo_width(), pane.winfo_height())
            if key != previous:
                previous = key
                if raw and min(key[1:]) > 4:
                    im = Image.open(io.BytesIO(raw))
                    im.thumbnail(key[1:], Image.Resampling.BILINEAR)
                    pane.image = ImageTk.PhotoImage(im)
                    pane.config(text="", image=pane.image)
                else:
                    pane.config(
                        image="", text="等待手机画面\n\n在手机点「文件」→「实时画面」\n返回或锁屏即停止"
                    )
                    pane.image = None
            win.after(100, refresh)

        refresh()

    def copy_pair(self):
        if self.b.cfg.get("digest"):
            messagebox.showinfo("已配对", "更换手机时请先重新配对。")
            return
        if messagebox.askokcancel(
            "复制一次性配对串",
            "配对串可以授权手机控制电脑。请只通过可信方式传到自己的设备，并注意剪贴板同步。",
        ):
            self.win.clipboard_clear()
            self.win.clipboard_append(self.b.qr())
            self.b.last_note = "已复制配对串"

    def select_task(self):
        if not self.b.cfg.get("digest"):
            messagebox.showinfo("桌面任务", "先用手机扫码配对，再选择要显示的桌面会话。")
            return
        dlg = tk.Toplevel(self.win)
        dlg.title("在手机上查看桌面任务")
        dlg.configure(bg=BODY)
        dlg.transient(self.win)
        dlg.grab_set()
        self.label(dlg, "选择一个会话，在手机「电脑输入」页显示进度", 12, INK, True).pack(
            anchor="w", padx=18, pady=12
        )
        self.label(
            dlg, "回传回答、工具进度和问题。文字回复请聚焦原会话，原生授权仍在电脑处理。", 9, GREY
        ).pack(anchor="w", padx=18)
        table = tk.Listbox(
            dlg,
            width=62,
            height=12,
            bd=0,
            activestyle="none",
            highlightthickness=0,
            bg=WHITE,
            fg=INK,
            selectforeground=INK,
            selectbackground=ACCENT,
            font=(FONT, 10),
        )
        table.pack(fill="both", expand=True, padx=18, pady=12)
        entries = recent()
        for _, name, path in entries:
            table.insert("end", name)
        if not entries:
            table.insert("end", "没有找到可读的桌面会话")

        def selected(clear=False):
            choice = table.curselection()
            if not clear and (not entries or not choice):
                return
            target = None if clear else entries[choice[0]][2]
            if self.b.cfg.get("digest"):
                self.loop.call_soon_threadsafe(self.b.feed.select, target)
            dlg.destroy()

        self.btn(dlg, "停止跟随", lambda: selected(True)).pack(side="left", padx=18, pady=12)
        self.btn(dlg, "跟随所选会话", selected).pack(side="right", padx=18, pady=12)
        table.bind("<Double-1>", lambda e: selected())

    def choose(self):
        path = filedialog.askdirectory(title="选择允许 AI 处理的项目文件夹", mustexist=True)
        if path and self.confirm():
            asyncio.run_coroutine_threadsafe(self.b.clear(path), self.loop)

    def confirm(self):
        if not any(a.log for a in self.b.agents.values()):
            return True
        return messagebox.askokcancel("声桥", "将停止当前任务并清空手机对话，是否继续？")

    def forget(self):
        if messagebox.askokcancel("重新配对", "将撤销旧手机的访问权限，停止任务并生成新二维码。"):
            asyncio.run_coroutine_threadsafe(self.b.clear(), self.loop)

    def help(self):
        tunnel = self.b.tunnel()
        messagebox.showinfo(
            "连接帮助",
            (
                "当前为外网模式：电脑端已通过公网隧道转发，手机只需能上网，不必和电脑在同一网络。\n"
                "首次安装用浏览器扫左侧码，再用声桥扫右侧码。已配对的手机请直接覆盖安装。\n"
                "从 1.3.0 起，手机连接后自动下载新版，按系统提示安装。更换语音识别方式请点手机右上角「已连接」→「设置与历史」。\n\n"
                if tunnel
                else "两台设备使用同一 Wi-Fi，关闭手机上的代理和访客网络隔离。\n\n"
            )
            + "下载也可在手机浏览器输入 "
            + (self.install_addr() if tunnel else "http://" + self.b.ip + ":" + str(DOWNLOAD) + "/")
            + "\n\n"
            "如 Windows 阻止连接，请查阅随附说明。手机安装后，在声桥内扫码配对。\n\n"
            "电脑输入会覆盖剪贴板。AI 直发会按回车，请保持原会话输入框聚焦。手机可关闭直发。",
        )

    def close(self):
        if any(a.job for a in self.b.agents.values()) and not self.confirm():
            return
        self.win.destroy()


def main():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    win = tk.Tk()
    win.withdraw()
    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    b = None
    relay = None
    try:
        if not APK.is_file():
            raise ValueError("请把 VibeLink.apk 放回声桥目录")
        external = os.getenv("VIBELINK_REMOTE") == "1"
        if external:
            import remote

        b = Bridge(relay_url=remote.RELAY_URL if external else "")
        asyncio.run_coroutine_threadsafe(b.start(), loop).result(10)
        if external:
            relay = asyncio.run_coroutine_threadsafe(remote.main(), loop)
        Panel(win, b, loop)
        win.deiconify()
        win.mainloop()
    except Exception as e:
        (STATE / "startup.log").write_text(traceback.format_exc(), "utf8")
        messagebox.showerror(
            "声桥启动失败",
            "端口被占用，请检查声桥是否已经打开。"
            if isinstance(e, OSError) and e.errno in (10048, 10013)
            else str(e),
        )
    finally:
        if relay:
            relay.cancel()
        if b:
            try:
                asyncio.run_coroutine_threadsafe(b.close(), loop).result(10)
            except Exception:
                pass
        loop.call_soon_threadsafe(loop.stop)


if __name__ == "__main__":
    main()
