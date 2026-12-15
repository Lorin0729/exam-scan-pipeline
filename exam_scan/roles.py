"""笔迹角色判定：答案 / 解题过程 / 草稿 / 涂鸦 / 疑似批改符号。

不做逐像素的"印刷 vs 手写"分类（实测不可靠），只用位置和版面结构，
优先级从高到低：答案槽内 → 印版行内 → 题块内 → 页边。

判定结果是"角色"而不是"分数"：只有 answer 角色参与判分，
process 只作为错因证据，scratch 直接忽略，scribble 标记为无法辨认。
"""
import json
import os
import sys

import cv2
import numpy as np

from . import slots as S


def _printed_columns(row_starts, bin_w: int = 10, min_count: int = 4):
    """印版的两个左对齐列：题号列和选项列。"""
    if not row_starts:
        return []
    lo = min(row_starts)
    bins = {}
    for x in row_starts:
        bins[(x - lo) // bin_w] = bins.get((x - lo) // bin_w, 0) + 1
    need = max(min_count, int(len(row_starts) * 0.12))
    cols = [lo + k * bin_w + bin_w // 2 for k, v in sorted(bins.items()) if v >= need]
    return cols


def _bands(ink, thr=0.03, min_h=6):
    row = (ink > 0).sum(axis=1).astype(float) / ink.shape[1]
    on = row > thr
    out, s = [], None
    for y, v in enumerate(on):
        if v and s is None:
            s = y
        elif not v and s is not None:
            if y - s >= min_h:
                out.append((s, y))
            s = None
    if s is not None:
        out.append((s, len(on)))
    return out


def _printed_rects(ink, margin, line_h):
    """印版文本行矩形：行首对齐到版心列（正文列/选项列），且墨迹足够密。

    不看行高——分式、根号会把行撑到两倍高，用行高过滤会把整块印刷公式
    误判成学生书写（实测 Q4/Q7/Q8 的选项公式全部中招）。
    """
    cols = [margin + k * 55 for k in range(4)]
    rects = []
    for y0, y1 in _bands(ink):
        if y1 - y0 > line_h * 2.2:
            continue
        c = np.where(ink[y0:y1].any(axis=0))[0]
        if c.size == 0:
            continue
        # 密度按该行自身的墨迹跨度算，不能除以整页宽，否则"A. 4"这种短行会被判成稀疏
        seg = ink[y0:y1, int(c[0]):int(c[-1]) + 1]
        dens = float((seg > 0).mean())
        if dens < 0.05:
            continue
        if not any(abs(int(c[0]) - col) <= 28 for col in cols):
            continue
        rects.append((int(c[0]) - 8, y0 - 4, int(c[-1]) + 8, y1 + 4))
    return rects


def _in(box, x, y) -> bool:
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def detect_roles(gray: np.ndarray, layout: dict):
    ink = S.binarize(gray)
    line_h = layout["line_h"]
    printed = _printed_rects(ink, layout["margin"], line_h)

    # 先把笔画连成"书写块"，避免把一个式子的 5 个数字判成 5 个角色
    body = cv2.morphologyEx(ink, cv2.MORPH_CLOSE,
                            cv2.getStructuringElement(cv2.MORPH_RECT, (13, 5)))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(body, connectivity=8)

    slot_boxes = []
    for q in layout["questions"]:
        for si, s in enumerate(q["slots"]):
            slot_boxes.append((q["index"], si, (s["x0"] - 8, s["y"] - 44, s["x1"] + 8, s["y"] + 12)))

    roles = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if area < 60:
            continue
        cx, cy = int(x + w / 2), int(y + h / 2)
        fill = area / float(w * h)

        role, q_index, s_index = "scratch", 0, -1
        for qi, si, box in slot_boxes:
            if _in(box, cx, cy):
                role, q_index, s_index = "answer", qi, si
                break
        else:
            if any(_in(r, cx, cy) for r in printed):
                role = "printed"
            else:
                for q in layout["questions"]:
                    if _in(q["block_box"], cx, cy):
                        role, q_index = "process", q["index"]
                        break

        if role in ("process", "scratch") and fill > 0.34 and h > line_h * 0.8:
            role = "scribble"

        roles.append({
            "role": role, "question": q_index, "slot": s_index,
            "bbox": [int(x), int(y), int(x + w), int(y + h)],
            "area": int(area), "fill": round(float(fill), 3),
        })

    # 疑似批改符号：细小、细长、紧贴答案槽右侧
    for r in roles:
        if r["role"] != "printed":
            continue
        x0, y0, x1, y1 = r["bbox"]
        h = y1 - y0
        if h > line_h * 0.6 or r["area"] > 900:
            continue
        for qi, si, box in slot_boxes:
            if box[2] - 10 <= x0 <= box[2] + 60 and abs((y0 + y1) / 2 - (box[1] + box[3]) / 2) < 40:
                r["role"] = "mark?"
                r["question"] = qi
                break

    summary = {}
    for r in roles:
        summary[r["role"]] = summary.get(r["role"], 0) + 1

    # 同一个答案槽常被切成多块，只保留面积最大的一块，避免重复计数
    best = {}
    for r in roles:
        if r["role"] != "answer":
            continue
        key = (r["question"], r["slot"])
        if key not in best or r["area"] > best[key]["area"]:
            best[key] = r
    answer_keep = {id(r) for r in best.values()}
    roles = [r for r in roles if r["role"] != "answer" or id(r) in answer_keep]

    summary = {}
    for r in roles:
        summary[r["role"]] = summary.get(r["role"], 0) + 1
    return {"summary": summary, "roles": roles}


def draw(gray: np.ndarray, result: dict):
    colors = {
        "answer": (0, 0, 220),
        "process": (200, 120, 0),
        "scratch": (150, 150, 0),
        "scribble": (0, 0, 0),
        "mark?": (0, 160, 255),
    }
    vis = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    for r in result["roles"]:
        c = colors.get(r["role"])
        if not c:
            continue
        x0, y0, x1, y1 = r["bbox"]
        cv2.rectangle(vis, (x0, y0), (x1, y1), c, 2)
        cv2.putText(vis, r["role"][:4], (x0, max(y0 - 4, 12)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, c, 1)
    return vis


def _main():
    import argparse

    import pypdfium2 as pdfium

    from .capabilities import CapabilityMissing, require
    from .contracts import EXIT_CONTRACT, ContractError, load_layout, resolve_dpi

    p = argparse.ArgumentParser(description="笔迹角色判定")
    p.add_argument("--pdf", required=True)
    p.add_argument("--page", type=int, default=1)
    p.add_argument("--layout", required=True)
    p.add_argument("--dpi", type=int, default=None,
                   help="默认取 layout.json 的 dpi；显式指定且不一致会报错")
    p.add_argument("--out", default="out/roles.json")
    p.add_argument("--overlay", default="out/roles.png")
    a = p.parse_args()

    try:
        require("numpy", "cv2", "pdfium")
    except CapabilityMissing as exc:
        print(exc, file=sys.stderr)
        raise SystemExit(3)

    try:
        layout = load_layout(a.layout)
        dpi = resolve_dpi(layout, a.dpi)
    except ContractError as exc:
        print(f"契约校验失败：{exc}", file=sys.stderr)
        raise SystemExit(EXIT_CONTRACT)

    doc = pdfium.PdfDocument(a.pdf)
    gray = np.array(doc[a.page - 1].render(scale=dpi / 72).to_pil().convert("L"))

    res = detect_roles(gray, layout)
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)

    print("角色统计：")
    for k, v in sorted(res["summary"].items(), key=lambda kv: -kv[1]):
        print(f"  {k:9s} {v}")
    for r in res["roles"]:
        if r["role"] in ("answer", "mark?", "scribble"):
            print(f"  第{r['question']:2d}题 {r['role']:7s} bbox={r['bbox']}")

    cv2.imwrite(a.overlay, draw(gray, res))
    print("json ->", a.out, " overlay ->", a.overlay)


if __name__ == "__main__":
    _main()
