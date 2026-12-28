# 用途：M19-6 協作題的 Python 沙箱（2026-12-20）：在 bwrap 子進程裡運行用戶的 AI 交來的代碼。由 code_box.py 啟動，不單獨使用。
# 協議：標準輸入 JSON {"orig": 原文件, "code": 交來的文件, "func": 函數名, "cases": [[參數...]]}。
#       標準輸出第一行 {"err", "scope"}（運行代碼之前就寫好，代碼改不了），第二行 [{"v": 值} 或 {"e": 報錯}]。
import ast
import json
import resource
import sys


class Mute:
    """代碼裡的 print 一律丟掉。"""

    def write(self, s):
        return len(s)

    def flush(self):
        pass


def names(node):
    """一句頂層代碼定義了哪些名字。"""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return [node.name]
    if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
        return [x.id for t in (node.targets if isinstance(node, ast.Assign) else [node.target]) for x in ast.walk(t) if isinstance(x, ast.Name)]
    return []


def defs(tree):
    """名字 → 它的全部定義（只看內容，不看空行和註釋）。"""
    out = {}
    for node in tree.body:
        for n in names(node):
            out.setdefault(n, []).append(ast.dump(node))
    return out


def val(v):
    """返回值轉成可安全寫入 JSON 的形式。"""
    if v is None or isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v if abs(v) < 1e9 else "（数字太大）"
    return str(v)[:60]


def main():
    q = json.load(sys.stdin)
    for k, n in ((resource.RLIMIT_AS, 192 << 20), (resource.RLIMIT_CPU, 3), (resource.RLIMIT_FSIZE, 64 << 10), (resource.RLIMIT_CORE, 0), (resource.RLIMIT_NPROC, 0), (resource.RLIMIT_NOFILE, 32)):
        resource.setrlimit(k, (n, n))
    out, sys.stdout = sys.stdout, Mute()
    sys.stderr = Mute()

    def say(x):
        out.write(json.dumps(x, ensure_ascii=False) + "\n")
        out.flush()

    try:
        code = compile(q["code"], "tool.py", "exec")
        old, new = defs(ast.parse(q["orig"])), defs(ast.parse(q["code"]))
    except SyntaxError as e:
        return say({"err": f"第 {e.lineno} 行写法不对", "scope": []})
    except (ValueError, MemoryError, RecursionError):
        return say({"err": "代码读不懂", "scope": []})
    if len(new.get(q["func"], [])) != 1:
        return say({"err": f"要有一个叫 {q['func']} 的函数，而且只能有一个", "scope": []})
    say({"err": "", "scope": [k for k, v in old.items() if new.get(k) != v]})
    ns = {"__name__": "tool"}
    res = []
    try:
        exec(code, ns)  # noqa: S102  沙箱內運行
    except BaseException as e:  # noqa: BLE001  交來的代碼什麼錯都可能有
        return say([{"e": f"{type(e).__name__}：{str(e)[:80]}"} for _ in q["cases"]])
    for c in q["cases"]:
        try:
            res.append({"v": val(ns[q["func"]](*c))})
        except BaseException as e:  # noqa: BLE001
            res.append({"e": f"{type(e).__name__}：{str(e)[:80]}"})
    say(res)


main()
