"""答案槽检测：从黑白扫描件里找出「学生该写答案的位置」。

不依赖空白卷，只用印版自带的结构线。难点在于同一张纸上三种横线长得很像：

    答案横线   线上方有题干/字，下方是空白
    分数线     上下都有墨迹（分子、分母）
    根号横线   线在上、被开方数在下，左端有下行斜钩

判别只看三个密度：线上方、线下方、左端下方。顺序不能换，
必须先排除根号，否则根号会被当成答案横线（实测会把 6 条根号全部误判）。
"""
from dataclasses import dataclass

import cv2
import numpy as np

ANSWER, FRACTION, RADICAL, UNKNOWN = "answer", "fraction", "radical", "unknown"


@dataclass
class Slot:
    x0: int
    y: int
    x1: int
    kind: str = ANSWER

    @property
    def width(self) -> int:
        return self.x1 - self.x0

    def box(self, top_pad: int = 34, bottom_pad: int = 10):
        """答案书写区：横线上方留出写字空间。"""
        return self.x0 - 4, self.y - top_pad, self.x1 + 4, self.y + bottom_pad


def binarize(gray: np.ndarray) -> np.ndarray:
    blur = cv2.GaussianBlur(gray, (3, 3), 0)
    _, ink = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    return ink


def _density(ink: np.ndarray, x0, x1, y0, y1) -> float:
    h, w = ink.shape
    x0, x1 = max(x0, 0), min(x1, w)
    y0, y1 = max(y0, 0), min(y1, h)
    if x1 <= x0 or y1 <= y0:
        return 0.0
    return float((ink[y0:y1, x0:x1] > 0).mean())


def detect_rules(ink: np.ndarray, min_len: int = 70, max_thick: int = 6):
    """水平长细结构线：下划线、分数线、根号横线、表格线。"""
    horiz = cv2.morphologyEx(
        ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (45, 1)))
    horiz = cv2.morphologyEx(
        horiz, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (41, 1)))
    n, _, stats, _ = cv2.connectedComponentsWithStats(horiz, connectivity=8)
    rules = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if w >= min_len and h <= max_thick and area / float(w * h) >= 0.55:
            rules.append(Slot(x, y, x + w))
    return rules


def classify_line(ink: np.ndarray, slot: Slot, gap: int = 6, reach: int = 30) -> str:
    up = _density(ink, slot.x0, slot.x1, slot.y - reach, slot.y - gap)
    dn = _density(ink, slot.x0, slot.x1, slot.y + gap, slot.y + reach)
    hook = _density(ink, slot.x0 - 14, slot.x0 + 18, slot.y + 1, slot.y + reach)
    if up < 0.05 and dn > 0.10 and hook > 0.10:
        return RADICAL
    if up > 0.10 and dn < 0.045:
        return ANSWER
    if up > 0.10 and dn > 0.10:
        return FRACTION
    return UNKNOWN


def detect_slots(gray: np.ndarray, merge_gap: int = 40, y_tol: int = 6):
    """返回按 y 排序的答案槽。"""
    ink = binarize(gray)
    slots = []
    for s in detect_rules(ink):
        s.kind = classify_line(ink, s)
        if s.kind == ANSWER:
            slots.append(s)
    slots.sort(key=lambda s: (s.y, s.x0))

    merged = []
    for s in slots:
        for m in merged:
            if abs(s.y - m.y) <= y_tol and s.x0 - m.x1 <= merge_gap and s.x0 >= m.x0 - merge_gap:
                m.x1 = max(m.x1, s.x1)
                break
        else:
            merged.append(Slot(s.x0, s.y, s.x1))
    return merged


def draw(gray: np.ndarray, slots, color=(0, 0, 220)):
    vis = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    for s in slots:
        x0, y0, x1, y1 = s.box()
        cv2.rectangle(vis, (x0, y0), (x1, y1), color, 2)
    return vis


def _main():
    import argparse
    import os

    import pypdfium2 as pdfium

    p = argparse.ArgumentParser(description="检测答案槽（下划线/横线型）")
    p.add_argument("--pdf", required=True)
    p.add_argument("--page", type=int, default=1, help="页码，从 1 开始")
    p.add_argument("--dpi", type=int, default=300)
    p.add_argument("--out", default="out/slots.png")
    a = p.parse_args()

    doc = pdfium.PdfDocument(a.pdf)
    gray = np.array(doc[a.page - 1].render(scale=a.dpi / 72).to_pil().convert("L"))
    slots = detect_slots(gray)
    print(f"答案槽 {len(slots)} 个")
    for s in slots:
        print(f"  y={s.y:4d} x={s.x0:4d}-{s.x1:4d} len={s.width:4d}")

    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    cv2.imwrite(a.out, draw(gray, slots))
    print("overlay ->", a.out)


if __name__ == "__main__":
    _main()
