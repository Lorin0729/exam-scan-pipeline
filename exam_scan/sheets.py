# -*- coding: utf-8 -*-
"""版面切条与拼图：把扫描试卷裁成可批量阅读的图片条带。

用法：
    python -m exam_scan.sheets --pdf paper.pdf --layout examples/layout.json --out out/sheets

layout.json 结构：
{
  "dpi": 400,
  "x0_ratio": 0.05,
  "pages": {
    "1": {"x1": 0.75, "strips": [[168, 520], [510, 862]]}
  }
}
其中 strips 使用 200dpi 下的纵坐标，便于按原扫描稿标定；x1 为右边界比例。
"""
import argparse
import json
import os

import pypdfium2 as pdfium
from PIL import Image, ImageDraw


def load_layout(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def render_page(pdf, pno, dpi):
    return pdf[pno - 1].render(scale=dpi / 72).to_pil()


def crop_strip(img, dpi, x0_ratio, x1_ratio, y0, y1):
    k = dpi / 200.0
    w, h = img.size
    return img.crop((int(w * x0_ratio), int(y0 * k), int(w * x1_ratio), int(y1 * k)))


def build_sheets(pdf_path, layout_path, out_dir, per_sheet=3):
    os.makedirs(out_dir, exist_ok=True)
    layout = load_layout(layout_path)
    dpi = layout.get("dpi", 400)
    x0_ratio = layout.get("x0_ratio", 0.04)
    pdf = pdfium.PdfDocument(pdf_path)
    made = []
    for pno_s, cfg in layout["pages"].items():
        pno = int(pno_s)
        img = render_page(pdf, pno, dpi)
        x1_ratio = cfg.get("x1", 0.75)
        strips = [crop_strip(img, dpi, x0_ratio, x1_ratio, y0, y1) for y0, y1 in cfg["strips"]]
        for i in range(0, len(strips), per_sheet):
            group = strips[i:i + per_sheet]
            gap = 8
            w = max(s.width for s in group)
            h = sum(s.height for s in group) + gap * (len(group) - 1)
            canvas = Image.new("RGB", (w, h), "white")
            draw = ImageDraw.Draw(canvas)
            y = 0
            for s in group:
                canvas.paste(s, (0, y))
                draw.line([(0, max(0, y - 2)), (w, max(0, y - 2))], fill=(190, 0, 0), width=3)
                y += s.height + gap
            name = os.path.join(out_dir, f"p{pno}_sheet{i // per_sheet + 1}.jpg")
            canvas.save(name, quality=90)
            made.append(name)
    return made


def main():
    ap = argparse.ArgumentParser(description="扫描试卷 → 批量阅读拼图")
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--layout", required=True)
    ap.add_argument("--out", default="out/sheets")
    ap.add_argument("--per-sheet", type=int, default=3)
    args = ap.parse_args()
    for name in build_sheets(args.pdf, args.layout, args.out, args.per_sheet):
        print(name)


if __name__ == "__main__":
    main()
