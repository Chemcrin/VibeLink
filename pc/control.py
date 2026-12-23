"""Desktop views of the paired phone's sessions, plus local-only provider setup."""

import asyncio
import json
import secrets
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import providers

INK = "#152622"
GREEN = "#b8f56e"
SOFT = "#e4eee0"
MUTED = "#586d63"
FONT = "Microsoft YaHei UI"


def show_tasks(panel):
    w = tk.Toplevel(panel.win)
    w.title("手机会话 · 声桥")
    w.configure(bg="white")
    w.geometry(f"{panel.u(670)}x{panel.u(540)}")
    head = tk.Frame(w, bg=INK)
    head.pack(fill="x")
    panel.label(head, "手机会话", 14, "white", True).pack(side="left", padx=15, pady=16)
    service = ttk.Combobox(head, state="readonly", width=19, font=(FONT, 11))
    service.pack(side="right", padx=15)
    summary = panel.label(w, "", 10, MUTED)
    summary.pack(fill="x", padx=15, pady=10, anchor="w")
    body = tk.Text(
        w, wrap="word", bg="#f2f6f0", fg=INK, font=(FONT, 11), bd=0, padx=15, pady=10, spacing3=8
    )
    body.tag_configure("me", foreground="#216037")
    body.tag_configure("step", foreground=MUTED, font=(FONT, 10))
    body.tag_configure("error", foreground="#aa341a")
    body.config(state="disabled")
    body.pack(fill="both", expand=True, padx=15)
    panel.label(w, "会话由声桥管理。授权或回答结构化问题时，请使用已配对的手机。", 9, MUTED).pack(
        pady=10
    )
    revision = None

    def refresh():
        nonlocal revision
        if not w.winfo_exists():
            return
        pool = panel.b.agents
        labels = [a.provider.label for a in pool.values()]
        if tuple(service["values"]) != tuple(labels):
            selection = service.get()
            service["values"] = labels
            service.current(labels.index(selection) if selection in labels else 0)
        if service.current() < 0:
            service.current(0)
        agent = list(pool.values())[service.current()]
        stamp = (agent.kind, panel.b.revision)
        if stamp != revision:
            state = agent.state()
            session = getattr(agent.client, "session", None)
            desc = "会话尾号 " + str(session)[-8:] if session else "发送第一条消息后建立会话"
            mode = {"codex": "Codex 后台会话", "acp": "ACP 后台会话", "chat": "聊天接口"}[
                agent.provider.kind
            ]
            summary.config(text="  ·  ".join([mode, state["status"], desc]))
            top = body.yview()
            body.config(state="normal")
            body.delete("1.0", "end")
            for row in state["log"].copy():
                kind = row["type"]
                who = {"me": "我", "ai": agent.provider.label, "error": "错误", "step": "进度"}.get(
                    kind, ""
                )
                body.insert("end", who + "   " + row["text"] + "\n", kind)
            if not state["log"]:
                body.insert("end", "在手机上切换到这个 AI 并发送消息，进度会同步显示在这里。", "step")
            if state["question"]:
                q = state["question"]
                body.insert(
                    "end",
                    "等待手机确认   "
                    + (q.get("title") or "\n".join(i["title"] for i in q["items"]))
                    + "\n",
                    "error",
                )
            body.config(state="disabled")
            if not revision or stamp[0] != revision[0] or top[1] > 0.96:
                body.see("end")
            else:
                body.yview_moveto(top[0])
            revision = stamp
        w.after(500, refresh)

    refresh()


def setup(panel):
    w = tk.Toplevel(panel.win)
    w.title("管理 AI 服务")
    w.configure(bg="white")
    w.transient(panel.win)
    w.grab_set()
    items = providers.load(panel.b.providers_path)
    selection = None
    row = tk.Frame(w, bg=INK)
    row.pack(fill="x")
    panel.label(row, "AI 服务", 14, "white", True).pack(side="left", padx=16, pady=14)
    panel.label(row, "Codex 和 DeepSeek Harness 已内置", 9, GREEN).pack(side="right", padx=16)
    table = tk.Listbox(
        w,
        height=4,
        width=62,
        bd=0,
        activestyle="none",
        exportselection=False,
        bg="#f2f6f0",
        font=(FONT, 10),
        fg=INK,
        selectforeground=INK,
        selectbackground=GREEN,
    )
    table.pack(fill="x", padx=16, pady=(14, 5))

    def populate():
        table.delete(0, "end")
        for x in items:
            table.insert("end", x["label"] + "    /    " + (x.get("model") or "ACP 本地程序"))

    populate()
    form = tk.Frame(w, bg="white")
    form.pack(fill="x", padx=16, pady=8)
    form.columnconfigure(1, weight=1)
    names = ["服务类型", "手机显示名称", "接口根地址", "模型 ID", "密钥环境变量"]
    entries = []
    titles = []
    for i, name in enumerate(names):
        t = panel.label(form, name, 10, INK)
        t.grid(row=i, column=0, padx=(0, 12), pady=5, sticky="w")
        titles.append(t)
        if i == 0:
            v = ttk.Combobox(
                form,
                state="readonly",
                values=list(providers.PRESETS) + ["本地 ACP 程序"],
                font=(FONT, 10),
            )
        else:
            v = ttk.Entry(form, width=42, font=(FONT, 10))
        v.grid(row=i, column=1, sticky="ew", pady=5, ipady=4)
        entries.append(v)
    images = tk.BooleanVar()
    tk.Checkbutton(
        form, text="该模型支持图片输入", variable=images, bg="white", fg=INK, font=(FONT, 10)
    ).grid(row=5, column=1, sticky="w")
    note = panel.label(w, "", 9, MUTED)
    note.pack(padx=16, anchor="w")

    def value(index, text):
        v = entries[index]
        v.delete(0, "end")
        v.insert(0, text)

    def browse():
        path = filedialog.askopenfilename(parent=w, filetypes=[("Windows 程序", "*.exe")])
        if path:
            value(2, path)

    choose = panel.btn(form, "浏览", browse)

    def preset(*args):
        name = entries[0].get()
        acp = name == "本地 ACP 程序"
        titles[2].config(text="本机程序" if acp else names[2])
        titles[3].config(text="参数 JSON 数组" if acp else names[3])
        if acp:
            titles[4].grid_remove()
            entries[4].grid_remove()
            choose.grid(row=2, column=2, padx=4)
            note.config(text='仅选择可信程序。例  ["acp"]  或  []。本机程序权限由其自身控制。')
        else:
            choose.grid_remove()
            titles[4].grid()
            entries[4].grid()
            note.config(text="只填写变量名，不要输入密钥。本机免密接口可留空。")
        base, key = providers.PRESETS.get(name, ("", ""))
        value(1, "" if name in ["自定义接口", "本地 ACP 程序"] else name)
        value(2, base)
        value(3, "[]" if acp else "")
        value(4, key)
        images.set(False)

    def new():
        nonlocal selection
        selection = None
        table.selection_clear(0, "end")
        entries[0].current(0)
        preset()

    def edit(*args):
        nonlocal selection
        if not table.curselection():
            return
        selection = table.curselection()[0]
        x = items[selection]
        acp = x["kind"] == "acp"
        entries[0].set("本地 ACP 程序" if acp else "自定义接口")
        preset()
        value(1, x["label"])
        value(2, x["command"][0] if acp else x["base_url"])
        value(3, json.dumps(x["command"][1:], ensure_ascii=False) if acp else x["model"])
        value(4, x.get("key_env", ""))
        images.set(x.get("images", False))

    def apply(remove=False):
        nonlocal items
        changed = items.copy()
        try:
            if selection is not None:
                old = items[selection]
                ag = panel.b.agents.get(old["id"])
                if ag and ag.job:
                    raise ValueError("请先停止该服务正在执行的任务")
                if (remove or ag and ag.log) and not messagebox.askokcancel(
                    "确认变更", "此操作会清除该服务当前的对话，继续吗？", parent=w
                ):
                    return
            if remove:
                if selection is None:
                    return
                changed.pop(selection)
            else:
                mode, label, base, model, key = [e.get().strip() for e in entries]
                acp = mode == "本地 ACP 程序"
                entry = dict(
                    id=items[selection]["id"] if selection is not None else "ai_" + secrets.token_hex(5),
                    label=label,
                    kind="acp" if acp else "chat",
                    images=images.get(),
                )
                if acp:
                    args = json.loads(model or "[]")
                    if not isinstance(args, list):
                        raise ValueError("参数需使用 JSON 数组")
                    entry["command"] = [base, *args]
                else:
                    entry.update(base_url=base, model=model, key_env=key)
                if selection is None:
                    changed.append(entry)
                else:
                    changed[selection] = entry
            providers.parse(changed)
            future = asyncio.run_coroutine_threadsafe(panel.b.update_providers(changed), panel.loop)
            future.result(6)
            items = changed
            populate()
            new()
            note.config(text="已保存，手机会自动刷新服务列表。")
        except Exception as exc:
            messagebox.showerror(
                "保存失败",
                str(exc) if isinstance(exc, ValueError) else "请检查配置文件与连接状态",
                parent=w,
            )

    entries[0].bind("<<ComboboxSelected>>", preset)
    table.bind("<<ListboxSelect>>", edit)
    actions = tk.Frame(w, bg="white")
    actions.pack(fill="x", padx=16, pady=14)
    for caption, action in [("添加新服务", new), ("删除所选", lambda: apply(True)), ("保存服务", apply)]:
        panel.btn(actions, caption, action).pack(side="left", padx=4)
    panel.btn(actions, "完成", w.destroy).pack(side="right")
    new()
