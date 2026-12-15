# -*- coding: utf-8 -*-
"""pytest 公共夹具：把仓库根目录加入 sys.path，并提供 examples 路径与自编合成 PDF。"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="session")
def repo_root():
    return ROOT


@pytest.fixture(scope="session")
def examples_dir(repo_root):
    return repo_root / "examples"


@pytest.fixture()
def synthetic_pdf(tmp_path):
    """生成两页 A4 自编 PDF，仅用于验证 examples/layout.json 的切条坐标。

    内容为程序绘制的占位文字与横线，不含任何真实试卷或个人信息。
    """
    from PIL import Image, ImageDraw

    pages = []
    for p in range(2):
        img = Image.new("RGB", (1654, 2339), "white")  # A4 @200dpi
        draw = ImageDraw.Draw(img)
        for i in range(18):
            y = 120 + i * 110
            draw.text((90, y), f"DEMO PAGE {p + 1} LINE {i + 1}", fill="black")
            draw.line([(90, y + 40), (1500, y + 40)], fill="black", width=2)
        pages.append(img)
    path = tmp_path / "synthetic_paper.pdf"
    pages[0].save(path, "PDF", resolution=200.0, save_all=True, append_images=pages[1:])
    return path
