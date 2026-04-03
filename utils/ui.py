from __future__ import annotations

from typing import Iterable


def card(
    title: str,
    lines: Iterable[str] | None = None,
    *,
    icon: str = "💎",
    tip: str | None = None,
) -> str:
    parts = [f"{icon} <b>{title}</b>", "<code>--------------------</code>"]
    if lines:
        for line in lines:
            parts.append(line)
    if tip:
        parts.extend(["<code>--------------------</code>", f"<i>{tip}</i>"])
    return "\n".join(parts)


def kv(label: str, value: str) -> str:
    return f"<b>{label}:</b> {value}"


def price_rub(value: int | str) -> str:
    return f"<code>{value}₽</code>"
