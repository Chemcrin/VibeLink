"""Turn-level, user-visible counters and choices. Never include reasoning or command output."""

import re
import secrets
import time


class Progress:
    def __init__(self):
        self.start = time.monotonic()
        self.end = None
        self.tools = self.finished = self.failed = self.tokens = self.characters = 0
        self.plan = ""
        self.ids = {}
        self.completed = set()
        self.files = set()

    def activity(self, ident, label, status):
        key = str(ident or len(self.ids))
        # Standardize the ACP and Codex status names.
        if key not in self.ids:
            self.ids[key] = label or "调用工具"
            self.tools += 1
            fresh = True
        else:
            fresh = False
        if (
            status in ("completed", "failed", "declined", "error", "cancelled")
            and key not in self.completed
        ):
            self.completed.add(key)
            self.finished += 1
            failed = status != "completed"
            self.failed += int(failed)
            return ("未完成 · " if failed else "完成 · ") + self.ids[key]
        return self.ids[key] if fresh else ""

    def snapshot(self):
        return dict(
            elapsed=int((self.end or time.monotonic()) - self.start),
            tools=self.tools,
            finished=self.finished,
            failed=self.failed,
            files=len(self.files),
            characters=self.characters,
            tokens=self.tokens,
            plan=self.plan,
        )


def question_items(qs):
    items = []
    if not isinstance(qs, list) or not 1 <= len(qs) <= 12:
        return []
    for q in qs:
        if not isinstance(q, dict) or q.get("isSecret") or q.get("is_secret"):
            return []
        title = q.get("question") or q.get("title")
        if not isinstance(title, str) or not title.strip() or len(title) > 4000:
            return []
        choices = []
        hints = []
        for o in (q.get("options") or [])[:12]:
            s = o.get("label") if isinstance(o, dict) else o
            if isinstance(s, str) and 0 < len(s) <= 500:
                choices.append(s)
                hints.append(str(o.get("description") or "")[:500] if isinstance(o, dict) else "")
        items.append(dict(title=title, options=choices, hints=hints))
    return items


def reply_card(text, uid=None):
    """Plain text follow-up suggestions only. Never treat them as an approval."""
    if not text:
        return None
    rows = [s.strip().strip("*") for s in text.strip().splitlines() if s.strip()]
    if not rows:
        return None
    options = []
    titles = []
    for s in rows[-12:]:
        match = re.match(r"^(?:[-•]\s+|(?:[A-Fa-f]|\d{1,2})[.、:：)）]\s*)(.{1,180})$", s)
        if match:
            options.append(match[1].strip("* "))
        elif re.search(r"[?？]|请选择|你希望|要不要|选哪个|哪一种", s):
            titles.append(s)
    if not titles or (len(options) < 2 and not text.strip().rstrip("*").endswith(("?", "？"))):
        return None
    if len(options) < 2:
        options = []
    return dict(
        id=uid or secrets.token_hex(10),
        type="reply",
        items=[dict(title=titles[-1][:1000], options=options[:8])],
    )


def answers(items, value):
    if (
        not isinstance(value, list)
        or len(value) != len(items)
        or not all(isinstance(x, str) and x.strip() and len(x) <= 4000 for x in value)
    ):
        raise ValueError("请回答所有问题，每项不超过 4000 字")
    if len(value) == 1:
        return value[0].strip()
    return "\n".join(f"{n}. {s.strip()}" for n, s in enumerate(value, 1))
