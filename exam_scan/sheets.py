# -*- coding: utf-8 -*-
"""版面切条与拼图：把扫描试卷裁成可批量阅读的图片条带。

用法：
    python -m exam_scan.sheets --pdf paper.pdf --strips examples/strips.json --out out/sheets

strips.json 结构（切条配置；页骨架 layout.json 不是这个格式）：
{
  "dpi": 400,
  "x0_ratio": 0.05,
  "pages": {
    "1": {"x1": 0.75, "strips": [[168, 520], [510, 862]]}
  }
}
其中 strips 使用 200dpi 下的纵坐标，便于按原扫描稿标定；x1 为右边界比例。
旧参数名 --layout 仍可用（已弃用），会提示改用 --strips。
"""
import argparse
import os
import sys

import pypdfium2 as pdfium
from PIL import Image, ImageDraw

from .contracts import EXIT_CONTRACT, ContractError, load_strips


def load_layout(path):
    """兼容旧调用：切条配置现名 strips.json，统一走契约校验。"""
    return load_strips(path)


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
    n_pages = len(pdf)
    made = []
    for pno_s, cfg in layout["pages"].items():
        pno = int(pno_s)
        if not 1 <= pno <= n_pages:
            raise ContractError(f"strips.json 指定第 {pno} 页，但 PDF 只有 {n_pages} 页")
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


def main(argv=None):
    ap = argparse.ArgumentParser(description="扫描试卷 → 批量阅读拼图（切条配置 strips.json）")
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--strips", help="切条配置 strips.json")
    ap.add_argument("--layout", help="（已弃用）等同 --strips")
    ap.add_argument("--out", default="out/sheets")
    ap.add_argument("--per-sheet", type=int, default=3)
    args = ap.parse_args(argv)

    path = args.strips or args.layout
    if not path:
        ap.error("需要 --strips（切条配置 strips.json）")
    if args.layout and not args.strips:
        print("警告：--layout 已弃用，请改用 --strips；切条配置现名 strips.json",
              file=sys.stderr)
    try:
        made = build_sheets(args.pdf, path, args.out, args.per_sheet)
    except ContractError as exc:
        print(f"契约校验失败：{exc}", file=sys.stderr)
        raise SystemExit(EXIT_CONTRACT)
    for name in made:
        print(name)


if __name__ == "__main__":
    main()
