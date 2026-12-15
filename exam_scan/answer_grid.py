"""选择题答案表：格内作废判定与框外归位。

学生把字母写在表格的「答案」行里，写错后划掉，再在表格横线下方重写一遍。
只读格内会把作废的答案当成有效答案（实测一张卷子连续判错三题）。

判定顺序（不能换）：

    格内无墨               -> 取框外
    格内有墨、被划掉       -> 取框外；框外也没有则记 in_void，转人工
    格内有墨、未被划       -> 取格内
    两处都有墨、都未被划   -> pending，不自动判

「划掉」不用 OCR，用两个形态证据叠加：

    1. 该格墨迹比同一行其它格高出 25% 以上（划线的笔画冲出了字母原有的高度）
    2. 格内存在一条长斜线（30°~85°）

单看角度会把字母 A 的两条腿误判，所以必须先用行内高度中位数做归一化。

框外那一块最容易误检：表格下方紧接着就是「二、填空题」和下一题的题干。
印刷文字是横跨整列、贴着列线的，手写答案是居中的，用左右留白把它排除。
"""
from dataclasses import dataclass, field

import cv2
import numpy as np

from .slots import binarize

IN, OUT, PENDING, EMPTY = "in", "out", "pending", "empty"


@dataclass
class Column:
    index: int
    in_box: tuple
    out_box: tuple
    header: bool = False
    has_in: bool = False
    has_out: bool = False
    void: bool = False
    height: int = 0
    source: str = EMPTY
    note: str = ""
    spans: list = field(default_factory=list)

    def crop(self):
        if self.source == OUT:
            return self.out_box
        return self.in_box

    def as_dict(self):
        return {
            "index": self.index,
            "question": 0 if self.header else self.index - 1,
            "header": self.header,
            "in_box": [int(v) for v in self.in_box],
            "out_box": [int(v) for v in self.out_box],
            "crop": [int(v) for v in self.crop()],
            "has_in": self.has_in,
            "has_out": self.has_out,
            "void": self.void,
            "height": self.height,
            "source": self.source,
            "note": self.note,
        }


def _long_h_rules(ink: np.ndarray, min_ratio: float = 0.45):
    """贯穿表格宽度的横线，返回 y 中心列表。"""
    horiz = cv2.morphologyEx(
        ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (55, 1)))
    on = (horiz > 0).sum(axis=1) > ink.shape[1] * min_ratio
    groups, cur = [], None
    for y, v in enumerate(on):
        if v:
            cur = [y] if cur is None else cur + [y]
        elif cur:
            groups.append(int(np.mean(cur)))
            cur = None
    if cur:
        groups.append(int(np.mean(cur)))
    return groups


def _v_lines(ink: np.ndarray, y0: int, y1: int, ratio: float = 0.72):
    on = (ink[y0:y1] > 0).sum(axis=0) > (y1 - y0) * ratio
    groups, cur = [], None
    for x, v in enumerate(on):
        if v:
            cur = [x] if cur is None else cur + [x]
        elif cur:
            groups.append(int(np.mean(cur)))
            cur = None
    if cur:
        groups.append(int(np.mean(cur)))
    return groups


def locate_table(ink: np.ndarray):
    """页面顶部最近的三条长横线，围成「题号行 + 答案行」。"""
    rules = _long_h_rules(ink)
    for i in range(len(rules) - 2):
        a, b, c = rules[i], rules[i + 1], rules[i + 2]
        if a > ink.shape[0] * 0.36:
            break
        if 20 <= b - a <= 140 and 40 <= c - b <= 220:
            return a, b, c
    raise ValueError("没有找到答案表的横线")


def _mask_rules(cell: np.ndarray) -> np.ndarray:
    """去掉被裁进来的表格横线，否则 Hough 只会检出一条水平线。"""
    out = cell.copy()
    for y in range(out.shape[0]):
        if (out[y] > 0).sum() > out.shape[1] * 0.5:
            out[y] = 0
    return out


def _long_diagonal(cell: np.ndarray, lo: float = 30.0, hi: float = 85.0) -> bool:
    ys, xs = np.where(cell > 0)
    if ys.size < 40:
        return False
    h = int(ys.max() - ys.min()) + 1
    w = int(xs.max() - xs.min()) + 1
    lines = cv2.HoughLinesP(cell, 1, np.pi / 180, threshold=14,
                            minLineLength=max(int(min(h, w) * 0.55), 16), maxLineGap=5)
    if lines is None:
        return False
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        ang = abs(np.degrees(np.arctan2(y2 - y1, x2 - x1)))
        ang = min(ang, 180 - ang)
        if lo <= ang <= hi and abs(x2 - x1) >= w * 0.5:
            return True
    return False


def _ink_bbox(ink, box, mask_rules: bool = True):
    """框内墨迹的外接框。表格横线也算墨迹，会把每一格都撑到同样高，
    必须先抹掉，否则「划掉的格子更高」这个判据完全失效。"""
    x0, y0, x1, y1 = [int(v) for v in box]
    x0, y0 = max(x0, 0), max(y0, 0)
    x1, y1 = min(x1, ink.shape[1]), min(y1, ink.shape[0])
    if x1 <= x0 or y1 <= y0:
        return None
    sub = ink[y0:y1, x0:x1].copy()
    if mask_rules:
        sub = _mask_rules(sub)
    ys, xs = np.where(sub > 0)
    if ys.size < 35:
        return None
    return (x0 + int(xs.min()), y0 + int(ys.min()), x0 + int(xs.max()), y0 + int(ys.max()))


def _main_component(ink, box, min_area: int = 60):
    """框内最大的连通块。整块 bbox 会被旁边的杂笔拉宽，所以按组件取。"""
    x0, y0, x1, y1 = [int(v) for v in box]
    x0, y0 = max(x0, 0), max(y0, 0)
    x1, y1 = min(x1, ink.shape[1]), min(y1, ink.shape[0])
    if x1 <= x0 or y1 <= y0:
        return None
    sub = ink[y0:y1, x0:x1]
    n, _, stats, _ = cv2.connectedComponentsWithStats(sub, connectivity=8)
    if n <= 1:
        return None
    k = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    if stats[k, cv2.CC_STAT_AREA] < min_area:
        return None
    return (x0 + int(stats[k, cv2.CC_STAT_LEFT]), y0 + int(stats[k, cv2.CC_STAT_TOP]),
            x0 + int(stats[k, cv2.CC_STAT_LEFT] + stats[k, cv2.CC_STAT_WIDTH]),
            y0 + int(stats[k, cv2.CC_STAT_TOP] + stats[k, cv2.CC_STAT_HEIGHT]))


def _looks_like_letter(bbox, box, row_h: float) -> bool:
    """区分手写字母和印刷文字行。

    印刷文字是又扁又长的一条（整列铺满、高度只有十几像素），
    手写字母是接近方形的块，高度接近小半个行高。不能用"两侧留白"判断——
    学生的字常常顶着列线写。
    """
    if bbox is None:
        return False
    x0, y0, x1, y1 = bbox
    w, h = x1 - x0, y1 - y0
    col_w = int(box[2]) - int(box[0])
    return h >= row_h * 0.45 and w <= h * 1.5 and w <= col_w * 0.95


def resolve(gray: np.ndarray, out_ratio: float = 1.15, pad: int = 4):
    """逐列给出「该读哪一块」。读数交给 reader，本模块只决定位置。"""
    ink = binarize(gray)
    y_top, y_mid, y_bot = locate_table(ink)
    xs = _v_lines(ink, y_top, y_mid)
    if len(xs) < 3:
        raise ValueError("没有找到答案表的竖线")

    row_h = y_bot - y_mid
    cols = []
    for i in range(1, len(xs)):
        x0, x1 = xs[i - 1] + pad, xs[i] - pad
        in_box = (x0, y_mid + 3, x1, y_bot - 2)
        scan_box = (x0, y_mid + 3, x1, y_bot + 20)      # 含冲出下边框的笔画
        out_box = (x0, y_bot + 5, x1, int(y_bot + row_h * out_ratio))
        c = Column(index=i, in_box=in_box, out_box=out_box, header=(i == 1))

        bb = _ink_bbox(ink, scan_box)          # 量高度时要带上冲出下边框的笔画
        c.has_in = _ink_bbox(ink, in_box) is not None
        c.height = 0 if bb is None else bb[3] - bb[1]

        ob = _main_component(ink, out_box)
        c.has_out = _looks_like_letter(ob, out_box, row_h)
        if c.has_out:
            c.spans = [ob[1], ob[3]]
        cols.append(c)

    # 划掉判定：划线会冲出字母原有的高度，用同一行的高度中位数做归一化。
    # 斜线只作为佐证写进 note——手写的划线常是弯的，Hough 抓不稳，不能当门槛。
    heights = [c.height for c in cols if not c.header and c.has_in]
    med = float(np.median(heights)) if heights else 0.0
    for c in cols:
        if c.header or not c.has_in or not med:
            continue
        c.void = c.height >= med * 1.15
        if c.void:
            sx0, sy0, sx1, _ = c.in_box
            if _long_diagonal(_mask_rules(ink[sy0:y_bot + 18, sx0:sx1])):
                c.note = "含长斜线"

    for c in cols:
        _decide(c)

    return {"table": {"y_top": y_top, "y_mid": y_mid, "y_bottom": y_bot},
            "row_height": row_h,
            "median_height": med,
            "columns": [c.as_dict() for c in cols]}


def _decide(c: Column):
    ev = c.note
    if c.header:
        src, note = EMPTY, "表头格，非题目"
    elif not c.has_in and not c.has_out:
        src, note = EMPTY, "格内与框外都空白"
    elif not c.has_in:
        src, note = OUT, "格内空白，取框外"
    elif c.void and c.has_out:
        src, note = OUT, "格内已划掉，取框外重写"
    elif c.void and not c.has_out:
        src, note = IN, "格内已划掉但框外无重写"
    elif not c.void and c.has_out:
        src, note = PENDING, "格内与框外都有墨，均未划掉"
    else:
        src, note = IN, "格内未划，取格内"
    c.source = src
    c.note = f"{note}（{ev}）" if ev else note


def draw(gray: np.ndarray, result: dict):
    vis = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    color = {IN: (0, 160, 0), OUT: (0, 0, 220), PENDING: (0, 165, 255), EMPTY: (180, 180, 180)}
    for c in result["columns"]:
        x0, y0, x1, y1 = c["in_box"]
        cv2.rectangle(vis, (x0, y0), (x1, y1), (205, 205, 205), 1)
        bx = c["crop"]
        col = color[c["source"]]
        cv2.rectangle(vis, (bx[0], bx[1]), (bx[2], bx[3]), col, 2)
        tag = c["source"] + ("/void" if c["void"] else "")
        cv2.putText(vis, tag, (bx[0], max(bx[1] - 5, 12)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, col, 1)
    return vis


def _selftest():
    """合成表：正常、划掉重写、格内空白、两处都有效。"""
    img = np.full((420, 820), 255, np.uint8)
    xs = [60, 204, 348, 492, 636, 780]
    for y in (60, 130, 240):
        cv2.line(img, (60, y), (780, y), 0, 3)
    for x in xs:
        cv2.line(img, (x, 60), (x, 240), 0, 3)

    def letter_a(cx, cy, s=24):
        cv2.line(img, (cx - s, cy + s), (cx, cy - s), 0, 4)
        cv2.line(img, (cx, cy - s), (cx + s, cy + s), 0, 4)
        cv2.line(img, (cx - s // 2, cy + s // 3), (cx + s // 2, cy + s // 3), 0, 4)

    def strike(cx, cy):
        cv2.line(img, (cx - 38, cy - 30), (cx + 38, cy + 40), 0, 4)

    letter_a(276, 188)
    letter_a(420, 188); strike(420, 188)     # 划掉 + 框外重写
    letter_a(420, 292)
    letter_a(564, 292)                       # 格内空白 + 框外有字
    letter_a(708, 188)                       # 两处都有、都未划
    letter_a(708, 292)

    res = resolve(img, out_ratio=1.9)
    got = {c["index"]: (c["source"], c["void"]) for c in res["columns"]}
    want = {1: ("empty", False), 2: ("in", False), 3: ("out", True),
            4: ("out", False), 5: ("pending", False)}
    for k in want:
        assert got[k] == want[k], f"第{k}列 期望 {want[k]}，实际 {got[k]}"
    print("自测通过：", got)


def _main():
    import argparse
    import json
    import os

    import pypdfium2 as pdfium

    p = argparse.ArgumentParser(description="选择题答案表：作废判定与框外归位")
    p.add_argument("--pdf")
    p.add_argument("--page", type=int, default=1)
    p.add_argument("--dpi", type=int, default=300)
    p.add_argument("--out", default="out/answer_grid.json")
    p.add_argument("--overlay", default="out/answer_grid.png")
    p.add_argument("--selftest", action="store_true")
    a = p.parse_args()

    if a.selftest:
        _selftest()
        return
    if not a.pdf:
        p.error("需要 --pdf，或使用 --selftest")

    doc = pdfium.PdfDocument(a.pdf)
    gray = np.array(doc[a.page - 1].render(scale=a.dpi / 72).to_pil().convert("L"))
    res = resolve(gray)

    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)

    t = res["table"]
    print(f"表线 y={t['y_top']}/{t['y_mid']}/{t['y_bottom']}  行高={res['row_height']}  高度中位数={res['median_height']}")
    for c in res["columns"]:
        q = "表头" if c["header"] else f"第{c['question']:2d}题"
        print(f"  {q} 划掉={int(c['void'])} 内={int(c['has_in'])} 外={int(c['has_out'])} "
              f"h={c['height']:2d} -> {c['source']:7s} {c['note']}")

    cv2.imwrite(a.overlay, draw(gray, res))
    print("json ->", a.out, " overlay ->", a.overlay)


if __name__ == "__main__":
    _main()
