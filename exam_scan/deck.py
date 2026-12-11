# -*- coding: utf-8 -*-
"""从结构化题库 JSON 生成答案 PPT（16:9）。"""
import argparse
import json
import math
import os

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt

NAVY = RGBColor(0x1F, 0x3A, 0x5F)
DARK = RGBColor(0x2B, 0x2B, 0x2B)
GRAY = RGBColor(0x6B, 0x72, 0x80)
LIGHT = RGBColor(0xF6, 0xF8, 0xFB)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
ORANGE = RGBColor(0xC9, 0x5B, 0x1E)
TEAL = RGBColor(0x0F, 0x6E, 0x6E)
LINE = RGBColor(0xD8, 0xDE, 0xE6)
FONT = "微软雅黑"


class Deck:
    def __init__(self):
        self.prs = Presentation()
        self.prs.slide_width = Inches(13.333)
        self.prs.slide_height = Inches(7.5)
        self.blank = self.prs.slide_layouts[6]

    # ---------- 基础绘制 ----------
    def _bg(self, slide, color=LIGHT):
        s = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, self.prs.slide_width, self.prs.slide_height)
        s.fill.solid(); s.fill.fore_color.rgb = color
        s.line.fill.background(); s.shadow.inherit = False

    def _text(self, slide, x, y, w, h, s, size=14, color=DARK, bold=False,
              align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, spacing=1.0):
        tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = anchor
        p = tf.paragraphs[0]; p.alignment = align; p.line_spacing = spacing
        r = p.add_run(); r.text = s
        f = r.font; f.name = FONT; f.size = Pt(size); f.bold = bold; f.color.rgb = color

    def _header(self, slide, title, sub=""):
        bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, self.prs.slide_width, Inches(0.95))
        bar.fill.solid(); bar.fill.fore_color.rgb = NAVY
        bar.line.fill.background(); bar.shadow.inherit = False
        self._text(slide, 0.55, 0.18, 9.5, 0.6, title, 24, WHITE, True)
        if sub:
            self._text(slide, 9.6, 0.3, 3.3, 0.4, sub, 12, RGBColor(0xBF, 0xCF, 0xE3), False, PP_ALIGN.RIGHT)

    def _rule(self, slide, y, x0=0.55, x1=12.78, color=LINE):
        ln = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x0), Inches(y), Inches(x1 - x0), Emu(9525))
        ln.fill.solid(); ln.fill.fore_color.rgb = color
        ln.line.fill.background(); ln.shadow.inherit = False

    # ---------- 页面 ----------
    def cover(self, title, subtitle, meta):
        s = self.prs.slides.add_slide(self.blank)
        self._bg(s, NAVY)
        acc = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, Inches(5.55), self.prs.slide_width, Inches(0.16))
        acc.fill.solid(); acc.fill.fore_color.rgb = ORANGE
        acc.line.fill.background(); acc.shadow.inherit = False
        self._text(s, 0.9, 1.55, 11.5, 0.5, title, 20, RGBColor(0xBF, 0xCF, 0xE3))
        self._text(s, 0.9, 2.15, 11.5, 1.1, subtitle, 54, WHITE, True)
        self._text(s, 0.9, 3.5, 11.5, 0.5, meta, 17, RGBColor(0xD9, 0xE2, 0xEE))

    def fill_pages(self, items, per_slide=6):
        pages = math.ceil(len(items) / per_slide)
        for pi in range(pages):
            chunk = items[pi * per_slide:(pi + 1) * per_slide]
            s = self.prs.slides.add_slide(self.blank)
            self._bg(s)
            self._header(s, "一、填空题", f"第 {chunk[0]['n']}–{chunk[-1]['n']} 题")
            y = 1.18
            rowh = 5.8 / per_slide
            for d in chunk:
                self._text(s, 0.55, y + 0.10, 0.62, 0.5, f"{d['n']:02d}", 15, TEAL, True)
                qsize = 14 if len(d["q"]) <= 30 else 12.5
                self._text(s, 1.18, y + 0.06, 8.35, rowh - 0.1, d["q"], qsize, DARK, spacing=1.05)
                asize = 14 if len(d["a"]) <= 14 else (12.5 if len(d["a"]) <= 24 else 11)
                self._text(s, 9.55, y + 0.06, 3.25, rowh - 0.1, d["a"], asize, ORANGE, True, spacing=1.05)
                if d.get("note"):
                    self._text(s, 9.55, y + 0.55, 3.25, 0.4, d["note"], 8.5, GRAY)
                y += rowh
                self._rule(s, y - 0.04)

    def solution_pages(self, items):
        for d in items:
            s = self.prs.slides.add_slide(self.blank)
            self._bg(s)
            self._header(s, "二、解答题", f"第 {d['n']} 题")
            self._text(s, 0.55, 1.2, 0.8, 0.5, f"{d['n']}", 22, TEAL, True)
            self._text(s, 1.35, 1.22, 7.45, 1.3, d["q"], 12, DARK, spacing=1.15)
            box = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(9.1), Inches(1.25), Inches(3.7), Inches(1.2))
            box.fill.solid(); box.fill.fore_color.rgb = WHITE
            box.line.color.rgb = RGBColor(0xE3, 0xC6, 0xAE); box.shadow.inherit = False
            tf = box.text_frame; tf.word_wrap = True
            tf.margin_left = Inches(0.14); tf.margin_right = Inches(0.12); tf.margin_top = Inches(0.10)
            p = tf.paragraphs[0]
            r = p.add_run(); r.text = "答案"
            r.font.name = FONT; r.font.size = Pt(9); r.font.bold = True; r.font.color.rgb = GRAY
            p2 = tf.add_paragraph()
            r2 = p2.add_run(); r2.text = d["a"]
            r2.font.name = FONT; r2.font.size = Pt(13 if len(d["a"]) < 24 else 11)
            r2.font.bold = True; r2.font.color.rgb = ORANGE
            if d.get("note"):
                self._text(s, 1.35, 2.62, 7.45, 0.28, "关键步骤", 10, TEAL, True)
                self._text(s, 1.35, 2.95, 7.45, 3.9, d["note"], 11, GRAY, spacing=1.2)

    def notes_page(self, notes):
        if not notes:
            return
        s = self.prs.slides.add_slide(self.blank)
        self._bg(s)
        self._header(s, "阅卷说明")
        y = 1.3
        for head, body in notes:
            self._text(s, 0.75, y, 1.7, 0.4, head, 14, TEAL, True)
            self._text(s, 2.45, y, 10.1, 1.1, body, 12.5, DARK, spacing=1.15)
            y += 1.35

    def save(self, path):
        out_dir = os.path.dirname(os.path.abspath(path))
        os.makedirs(out_dir, exist_ok=True)
        self.prs.save(path)
        return len(self.prs.slides._sldIdLst)


def build(bank_path, out_path):
    with open(bank_path, "r", encoding="utf-8") as f:
        bank = json.load(f)
    deck = Deck()
    deck.cover(bank.get("title", "答案与要点"), bank.get("subtitle", "全卷答案与要点"), bank.get("meta", ""))
    items = bank["items"]
    fills = [d for d in items if d.get("type", "fill") == "fill"]
    sols = [d for d in items if d.get("type") == "solution"]
    deck.fill_pages(fills, bank.get("per_slide", 6))
    deck.solution_pages(sols)
    deck.notes_page(bank.get("notes", []))
    return deck.save(out_path)


def main():
    ap = argparse.ArgumentParser(description="题库 JSON → 答案 PPT")
    ap.add_argument("--bank", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    n = build(args.bank, args.out)
    print(f"saved {args.out} ({n} slides)")


if __name__ == "__main__":
    main()
