"""신규 모델 비교표를 PNG 이미지로 렌더링."""
import os
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT_CANDIDATES = [
    os.environ.get("FONT_PATH", ""),
    "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
    "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",
    "/System/Library/Fonts/Supplemental/AppleGothic.ttf",
]


def _font(size: int):
    for p in FONT_CANDIDATES:
        if p and Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def _wrap(draw, text, font, width):
    """픽셀 폭 기준 줄바꿈(한글은 글자 단위)."""
    lines, cur = [], ""
    for ch in str(text):
        if ch == "\n" or draw.textlength(cur + ch, font=font) > width:
            lines.append(cur)
            cur = "" if ch == "\n" else ch
        else:
            cur += ch
    lines.append(cur)
    return [l for l in lines if l.strip()] or [""]


def render_comparison(nm: dict, out: Path, date: str) -> Path:
    cols = nm.get("columns") or []
    rows = nm.get("rows") or []
    n = len(cols)
    label_w, col_w, pad = 170, 330, 14
    W = label_w + col_w * n + 2 * 24
    f_title, f_head, f_body = _font(30), _font(22), _font(19)
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))

    wrapped = []
    for r in rows:
        vals = (list(r.get("values", [])) + [""] * n)[:n]
        cells = [_wrap(probe, r.get("label", ""), f_head, label_w - 2 * pad)] + \
                [_wrap(probe, v, f_body, col_w - 2 * pad) for v in vals]
        h = max(len(c) for c in cells) * 28 + 2 * pad
        wrapped.append((cells, h))

    head_h, title_h = 56, 96
    verdict = _wrap(probe, f"💬 {nm.get('verdict', '')}".replace("💬 ", ""), f_body, W - 48)
    foot_h = len(verdict) * 28 + 40
    H = title_h + head_h + sum(h for _, h in wrapped) + foot_h
    img = Image.new("RGB", (W, H), "#f7f8fa")
    d = ImageDraw.Draw(img)

    d.text((24, 22), f"{nm.get('name', '')} 비교", font=f_title, fill="#111827")
    d.text((24, 64), f"{nm.get('vendor', '')} · {date}", font=f_body, fill="#6b7280")

    x0, y = 24, title_h
    d.rectangle([x0, y, W - 24, y + head_h], fill="#1f2937")
    for i, c in enumerate(cols):
        x = x0 + label_w + i * col_w
        d.text((x + pad, y + 15), c, font=f_head, fill="#fbbf24" if i == 0 else "#ffffff")
    y += head_h
    for ri, (cells, h) in enumerate(wrapped):
        d.rectangle([x0, y, W - 24, y + h], fill="#ffffff" if ri % 2 == 0 else "#eef1f5")
        d.rectangle([x0 + label_w, y, x0 + label_w + col_w, y + h], fill="#fff7e0")
        for ci, lines in enumerate(cells):
            x = x0 + (0 if ci == 0 else label_w + (ci - 1) * col_w)
            for li, line in enumerate(lines):
                d.text((x + pad, y + pad + li * 28), line,
                       font=f_head if ci == 0 else f_body,
                       fill="#111827" if ci == 0 else "#1f2937")
        y += h
    d.line([x0, y, W - 24, y], fill="#cbd5e1", width=2)
    for li, line in enumerate(verdict):
        d.text((24, y + 18 + li * 28), ("▶ " if li == 0 else "  ") + line, font=f_body, fill="#b45309")

    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return out
