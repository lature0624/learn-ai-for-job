# 用途：M19 協作題出題共用的小工具（2026-12-20）。
from __future__ import annotations

import random

PICK = 3
NO = "这个你定就好，不影响结果。"


def _opts(rng: random.Random, xs: list) -> list:
    xs = list(xs)
    rng.shuffle(xs)
    return xs


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) < 1e12


def mix(rng: random.Random, pairs: list) -> tuple[list, dict]:
    """初稿核對：從（對的說法, 錯的說法）裡抽 5 條，其中 2～3 條用錯的，次序打亂。返回 (review, {id: 是否正確})。"""
    pairs = rng.sample(pairs, 5)
    bad = set(rng.sample(range(5), rng.choice([2, 3])))
    return ([{"id": f"r{i + 1}", "text": p[i in bad]} for i, p in enumerate(pairs)], {f"r{i + 1}": i not in bad for i in range(5)})
