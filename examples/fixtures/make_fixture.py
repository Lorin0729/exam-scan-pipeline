# -*- coding: utf-8 -*-
"""生成合成 fixture：一页版式页 + 一页选择题答案表（纯几何图元，无真实试卷）。

    python examples/fixtures/make_fixture.py <outdir>

产出：
    page.pdf     10 个题号块 + 8 条题干笔画 + 2 条答案横线（第 3、7 题带手写块）
    grid.pdf     6 列答案表：表头 / 格内 / 划掉重写 / 框外 / 两处都有 / 空白
    strips.json  给 sheets 用的切条配置

刻意不用字体渲染：字形宽度会随字体与 OpenCV 版本漂移，几何图元才可复现
（见 ARCHITECTURE.md 5.3）。
"""
import json
import os
import sys

import cv2
import numpy as np
from PIL import Image

DPI = 300
W, H = 2480, 3508          # A4 @300dpi
ROW = 140                  # 与 layout 的行距估计一致


def _page():
    img = np.full((H, W), 255, np.uint8)
    for i in range(10):
        y = 300 + i * ROW
        # 题号块：18x40 的窄块；第 10 题画成两段（模拟两位数，仍未超过串宽 52）
        cv2.rectangle(img, (200, y), (218, y + 40), 0, -1)
        if i == 9:
            cv2.rectangle(img, (222, y), (240, y + 40), 0, -1)
        # 题干：8 条竖笔画
        for j in range(8):
            x = 280 + j * 40
            cv2.rectangle(img, (x, y), (x + 10, y + 28), 0, -1)
        if i in (2, 6):
            # 答案横线 + 线上方的"手写块"（正好落在槽位框内）
            line_y = y + 70
            cv2.line(img, (280, line_y), (580, line_y), 0, 3)
            cv2.rectangle(img, (470, line_y - 30), (540, line_y - 8), 0, -1)
    return img


def _grid():
    img = np.full((H, W), 255, np.uint8)
    xs = [200, 540, 880, 1220, 1560, 1900, 2240]
    for y in (200, 270, 430):
        cv2.line(img, (xs[0], y), (xs[-1], y), 0, 3)
    for x in xs:
        cv2.line(img, (x, 200), (x, 430), 0, 3)

    def letter(cx, y0):
        cv2.rectangle(img, (cx - 25, y0), (cx + 25, y0 + 100), 0, -1)

    letter(370, 300)                       # 列1 表头
    letter(710, 300)                       # 列2 格内
    letter(1050, 300)                      # 列3 格内 + 划掉 + 框外重写
    cv2.line(img, (960, 290), (1130, 440), 0, 6)
    letter(1050, 490)
    letter(1390, 490)                      # 列4 格内空白 + 框外
    letter(1730, 300)                      # 列5 两处都有、都未划
    letter(1730, 490)
    return img


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    outdir = argv[0] if argv else os.path.join("out", "fixtures")
    os.makedirs(outdir, exist_ok=True)

    Image.fromarray(_page()).convert("RGB").save(os.path.join(outdir, "page.pdf"), resolution=DPI)
    Image.fromarray(_grid()).convert("RGB").save(os.path.join(outdir, "grid.pdf"), resolution=DPI)

    strips = {"dpi": DPI, "x0_ratio": 0.08,
              "pages": {"1": {"x1": 0.92, "strips": [[300, 900], [880, 1480]]}}}
    with open(os.path.join(outdir, "strips.json"), "w", encoding="utf-8") as f:
        json.dump(strips, f, ensure_ascii=False, indent=2)
    print(outdir)


if __name__ == "__main__":
    main()
