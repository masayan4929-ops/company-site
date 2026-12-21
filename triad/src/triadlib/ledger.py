"""追記専用・ハッシュ連鎖つきJSONL台帳。過去行の改変は連鎖の不一致として検出される。"""
import datetime
import hashlib
import json
import os

GENESIS = "0" * 64


def canon(d):
    return json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def entry_hash(e):
    return hashlib.sha256(canon({k: v for k, v in e.items() if k != "hash"}).encode("utf-8")).hexdigest()


def read(path):
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def append(path, record, ts=None):
    """末尾にだけ追記する(openは常に'a')。既存行は書き換えない。"""
    entries = read(path)
    prev = entries[-1]["hash"] if entries else GENESIS
    e = dict(record)
    e["seq"] = len(entries) + 1
    e["prev_hash"] = prev
    e["ts"] = ts or datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    e["hash"] = entry_hash(e)
    with open(path, "a", encoding="utf-8") as f:
        f.write(canon(e) + "\n")
    return e


def head(path):
    entries = read(path)
    return {"count": len(entries), "hash": entries[-1]["hash"] if entries else GENESIS}


def check_chain(path):
    """問題の説明文リストを返す。空なら正常。"""
    problems = []
    prev = GENESIS
    for i, e in enumerate(read(path), 1):
        if e.get("seq") != i:
            problems.append(f"{os.path.basename(path)} seq={i}: 連番が不正")
        if e.get("prev_hash") != prev:
            problems.append(f"{os.path.basename(path)} seq={i}: 前行ハッシュ不一致(行の削除・挿入・改変)")
        if e.get("hash") != entry_hash(e):
            problems.append(f"{os.path.basename(path)} seq={i}: 内容ハッシュ不一致(改変)")
        prev = e.get("hash")
    return problems
