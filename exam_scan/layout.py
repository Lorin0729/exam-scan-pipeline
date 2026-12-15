"""版面骨架生成：把一页扫描件变成 layout.json。

产出每道题的锚点、题干框、题块框和答案槽，供批处理时按题裁图。
只依赖印版结构，不需要空白卷。

题号本身不做 OCR —— 检测器只认"左边距处的数字+小数点"这一形状，
所以输出的是有序 index，真实题号由读题步骤回填。
"""
import json
import os
from dataclasses import asdict, dataclass, field

import cv2
import numpy as np

from . import slots as S


@dataclass
class Question:
    index: int
    y: int
    stem_box: list
    block_box: list
    slots: list = field(default_factory=list)


def _components(ink):
    n, lab, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    return [(i, int(x), int(y), int(w), int(h), int(a)) for i, (x, y, w, h, a) in
            ((i, stats[i]) for i in range(1, n))]


def detect_anchors(ink, margin: int, line_h: int):
    """题号锚点 = 左边距处一串"窄字"（数字），且后面紧跟正文。

    不要求句点：两位数题号的句点常和末位数字粘连。中文正文首个字宽约
    40px，会被 w<=26 的宽度条件挡掉，所以不会把续行误当题号。
    """
    comps = _components(ink)
    narrow = []
    for i, x, y, w, h, a in comps:
        if 8 <= w <= 26 and line_h * 0.26 <= h <= line_h * 0.58:
            narrow.append((x, y, w, h))
    narrow.sort()

    anchors = []
    for x, y, w, h in narrow:
        if abs(x - margin) > 30:
            continue
        run_x1 = x + w
        for x2, y2, w2, h2 in narrow:
            if 0 <= x2 - run_x1 <= 10 and abs(y2 - y) <= 8 and w2 <= 26:
                run_x1 = x2 + w2
        if run_x1 - x > 52:          # 太宽的"串"不是题号
            continue
        after = ink[y:y + h, run_x1 + 2: run_x1 + 80]
        if not (after > 0).any():    # 后面必须还有正文
            continue
        anchors.append((int(y), int(x), int(h)))

    anchors.sort()
    merged = []
    for y, x, h in anchors:
        # 相邻题至少隔一行；间距过近的多半是行内数字被误认
        if merged and y - merged[-1][0] < line_h * 0.75:
            continue
        merged.append((y, x, h))
    return merged


def build_layout(gray: np.ndarray, dpi: int = 300, source: str = "", page: int = 1):
    ink = S.binarize(gray)
    H, W = ink.shape
    line_h = S.estimate_line_height(ink)

    row_starts = []
    for y0, y1 in _bands(ink):
        cols = np.where(ink[y0:y1].any(axis=0))[0]
        if cols.size:
            row_starts.append(int(cols[0]))
    margin = _body_margin(row_starts)

    anchors = detect_anchors(ink, margin, line_h)
    ys = [a[0] for a in anchors] + [H]

    questions = []
    for k, (y, x, h) in enumerate(anchors):
        next_y = ys[k + 1] if k + 1 < len(ys) else H
        questions.append(Question(
            index=k + 1,
            y=y,
            stem_box=[margin - 10, max(y - 10, 0), W, min(y + int(line_h * 1.4), H)],
            block_box=[margin - 10, max(y - 10, 0), W, min(next_y - 6, H)],
        ))

    slot_list = []
    for s in S.detect_slots(gray):
        owner = None
        for q in questions:
            if q.y <= s.y + 6:
                owner = q
        if owner is not None:
            owner.slots.append({"x0": s.x0, "y": s.y, "x1": s.x1})
        slot_list.append({"question": owner.index if owner else 0,
                          "x0": s.x0, "y": s.y, "x1": s.x1})

    return {
        "source": os.path.basename(source),
        "page": page,
        "dpi": dpi,
        "size": [W, H],
        "line_h": line_h,
        "margin": margin,
        "questions": [asdict(q) for q in questions],
        "slots": slot_list,
    }


def _body_margin(row_starts, bin_w: int = 10, min_count: int = 4) -> int:
    """版心左边界：取"重复出现的行首"里最靠左的那一簇。

    题号列最靠左且反复出现，选项列在右侧另一簇；手写笔迹的单个行首
    只会出现一两次，被 min_count 过滤掉。
    """
    if not row_starts:
        return 0
    lo = min(row_starts)
    bins = {}
    for x in row_starts:
        bins[(x - lo) // bin_w] = bins.get((x - lo) // bin_w, 0) + 1
    need = max(min_count, int(len(row_starts) * 0.12))
    valid = sorted(k for k, v in bins.items() if v >= need)
    return lo + valid[0] * bin_w + bin_w // 2 if valid else int(np.median(row_starts))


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


def draw(gray: np.ndarray, layout: dict):
    vis = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    for q in layout["questions"]:
        x0, y0, x1, y1 = q["block_box"]
        cv2.rectangle(vis, (x0, y0), (x1, y1), (0, 160, 0), 1)
        cv2.putText(vis, str(q["index"]), (x0 - 40, y0 + 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 220), 2)
        for s in q["slots"]:
            cv2.rectangle(vis, (s["x0"] - 4, s["y"] - 38), (s["x1"] + 4, s["y"] + 10),
                          (0, 0, 220), 2)
    return vis


def _main():
    import argparse

    import pypdfium2 as pdfium

    p = argparse.ArgumentParser(description="生成 layout.json（题号锚点 + 题干框 + 答案槽）")
    p.add_argument("--pdf", required=True)
    p.add_argument("--page", type=int, default=1)
    p.add_argument("--dpi", type=int, default=300)
    p.add_argument("--out", default="out/layout.json")
    p.add_argument("--overlay", default="out/layout.png")
    a = p.parse_args()

    doc = pdfium.PdfDocument(a.pdf)
    gray = np.array(doc[a.page - 1].render(scale=a.dpi / 72).to_pil().convert("L"))
    layout = build_layout(gray, a.dpi, a.pdf, a.page)
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)

    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(layout, f, ensure_ascii=False, indent=2)

    print(f"行距 {layout['line_h']}　左边距 {layout['margin']}")
    print(f"题号锚点 {len(layout['questions'])} 个，答案槽 {len(layout['slots'])} 个")
    for q in layout["questions"]:
        print(f"  #{q['index']:2d} y={q['y']:4d} 题块高={q['block_box'][3]-q['block_box'][1]:4d} "
              f"槽 {len(q['slots'])}")

    vis = draw(gray, layout)
    cv2.imwrite(a.overlay, vis)
    print("json ->", a.out, " overlay ->", a.overlay)


if __name__ == "__main__":
    _main()
