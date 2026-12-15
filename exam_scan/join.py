# -*- coding: utf-8 -*-
"""读数回填：readings.json + index_map.json → student.json。

layout 每页的 index 都从 1 开始（layout.json 现在带 page），join 负责把
(page, index) 映射成卷内真实题号，并按裁决结论决定"写答案"还是"转人工"。
补的是 ARCHITECTURE.md 的 P0-4：readings.json 与 grade 之间原本没有任何转换。

用法：
    python -m exam_scan.join --readings out/readings.json \
                             --index-map examples/index_map.json \
                             --out out/student.json
"""
import argparse
import json
import os
import sys

from .contracts import EXIT_CONTRACT, ContractError

ACCEPT = ("agree", "resolved")     # 可直接采信
WEAK = ("single",)                 # 采信但标记，批改时降权


def _real_number(reading, index_map, page):
    """(page, index) → 卷内真实题号。"""
    p = reading.get("page", page)
    if p is None:
        raise ContractError("读数项没有 page 字段，且未指定 --page：无法把页内 index 映射成题号")
    p = str(p)
    idx = int(reading["question"])
    labels = (index_map.get("labels") or {}).get(p) or {}
    if str(idx) in labels:
        return int(labels[str(idx)])
    offset = int(((index_map.get("pages") or {}).get(p) or {}).get("offset", 0))
    return offset + idx


def backfill(readings, index_map=None, page=None):
    """把裁决结果转成 grade 能吃的 student 结构（items + skipped）。"""
    index_map = index_map or {}
    if isinstance(readings, dict):
        readings = readings.get("items", [])
    items, skipped, seen = [], [], {}
    for r in readings:
        if "question" not in r:
            raise ContractError(f"读数项缺少 question：{r!r}")
        n = _real_number(r, index_map, page)
        value = str(r.get("value", "") or "").strip()
        verdict = r.get("verdict", "pending")
        if verdict in ACCEPT and value:
            entry = {"n": n, "a": value}
        elif verdict in WEAK and value:
            entry = {"n": n, "a": value, "confidence": "single"}
        else:
            skipped.append({"n": n, "reason": r.get("reason") or f"裁决 {verdict}，待人工"})
            continue
        if n in seen:
            print(f"警告：第 {n} 题有多个槽位读数，保留第一个（{seen[n]!r}），丢弃 {value!r}",
                  file=sys.stderr)
            continue
        seen[n] = value
        items.append(entry)
    items.sort(key=lambda d: d["n"])
    skipped.sort(key=lambda d: d["n"])
    return {"items": items, "skipped": skipped}


def _load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise ContractError(f"文件不存在：{path}")
    except json.JSONDecodeError as exc:
        raise ContractError(f"{path} 不是合法 JSON：{exc}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="读数回填：readings.json → student.json")
    ap.add_argument("--readings", required=True)
    ap.add_argument("--index-map", default="", help="index_map.json；缺省时按 page offset=0 且不换号")
    ap.add_argument("--page", type=int, default=None, help="读数缺 page 字段时统一按该页处理")
    ap.add_argument("--out", default="out/student.json")
    args = ap.parse_args(argv)

    try:
        readings = _load(args.readings)
        index_map = _load(args.index_map) if args.index_map else {}
        student = backfill(readings, index_map, args.page)
    except ContractError as exc:
        print(f"契约校验失败：{exc}", file=sys.stderr)
        raise SystemExit(EXIT_CONTRACT)

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(student, f, ensure_ascii=False, indent=2)
    print(f"采信 {len(student['items'])} 题　转人工 {len(student['skipped'])} 题 -> {args.out}")


if __name__ == "__main__":
    main()
