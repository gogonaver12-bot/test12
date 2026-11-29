"""16:9 강의 PPT 만들기 (python-pptx). 디자인은 'PLC 자동화 프로그램' 세션의 office_suite/ppt_maker 를 가져와 강의용으로 확장:
표지 → 목차 → 본문(글머리 + 오른쪽 이미지 + 발표자 노트) → 정리 → 출처."""
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

FONT = "맑은 고딕"
THEMES = {"파랑": ("1F4E79", "2E75B6"), "초록": ("375623", "70AD47"), "주황": ("843C0C", "ED7D31"),
          "회색": ("262626", "7F7F7F"), "보라": ("3F1D5C", "8E5CC2")}
W, H = 13.333, 7.5


def _text(s, txt, x, y, w, h, size, color, bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, bullets=False):
    tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap, tf.vertical_anchor = True, anchor
    for i, t in enumerate(txt if isinstance(txt, list) else [txt]):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        r = p.add_run()
        r.text = ("• " + t) if bullets else t
        r.font.name, r.font.size, r.font.bold, r.font.color.rgb = FONT, Pt(size), bold, color
        if bullets:
            p.space_after = Pt(12)
    return tb


def _rect(s, x, y, w, h, color):
    r = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    r.fill.solid()
    r.fill.fore_color.rgb = color
    r.line.fill.background()
    return r


def _notes(s, text):
    if text:
        s.notes_slide.notes_text_frame.text = text


def _head(s, title, dark, accent, white):
    _rect(s, 0, 0, W, 1.1, dark)
    _rect(s, 0, 1.1, W, 0.06, accent)
    _text(s, title, 0.6, 0.12, 12.1, 0.9, 28, white, True, anchor=MSO_ANCHOR.MIDDLE)


def _picture(s, img, x, y, maxw, maxh):
    pic = s.shapes.add_picture(str(img), Inches(x), Inches(y), height=Inches(maxh))
    if pic.width > Inches(maxw):
        ratio = Inches(maxw) / pic.width
        pic.width, pic.height = Inches(maxw), int(pic.height * ratio)
    pic.left = Inches(x) + int((Inches(maxw) - pic.width) / 2)
    return pic


def build(outline, path, theme="파랑", footer="", sources=()):
    """outline: {title, subtitle, slides:[{title, bullets, notes, image}], summary:[...]}"""
    dark, accent = (RGBColor.from_string(c) for c in THEMES.get(theme, THEMES["파랑"]))
    white, gray, light = RGBColor(255, 255, 255), RGBColor(0x33, 0x33, 0x33), RGBColor(0x88, 0x88, 0x88)
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(W), Inches(H)
    blank = prs.slide_layouts[6]

    s = prs.slides.add_slide(blank)  # 표지
    _rect(s, 0, 0, W, H, dark)
    _rect(s, 0.8, 3.95, 3.0, 0.08, accent)
    _text(s, outline["title"], 0.8, 1.9, 11.7, 1.9, 40, white, True, anchor=MSO_ANCHOR.BOTTOM)
    _text(s, outline.get("subtitle", ""), 0.8, 4.2, 11.7, 1.0, 20, RGBColor(0xDD, 0xDD, 0xDD))
    _notes(s, outline.get("opening", ""))

    slides = outline["slides"]
    s = prs.slides.add_slide(blank)  # 목차
    _head(s, "목차", dark, accent, white)
    items = [sl["title"] if len(sl["title"]) <= 24 else sl["title"][:23] + "…" for sl in slides][:12]
    half = (len(items) + 1) // 2 if len(items) > 6 else len(items)
    for col, chunk in enumerate((items[:half], items[half:])):
        if chunk:
            _text(s, [f"{i + 1 + col * half:02d}  {t}" for i, t in enumerate(chunk)], 0.8 + col * 6.2, 1.6, 5.9, 5.2,
                  20 if len(items) > 6 else 24, gray)
    _notes(s, "오늘 배울 순서를 짧게 안내합니다.")

    for no, sl in enumerate(slides, 3):
        s = prs.slides.add_slide(blank)
        _head(s, sl["title"], dark, accent, white)
        img = sl.get("image")
        has_img = bool(img and Path(img).is_file())
        b = [x for x in sl.get("bullets", []) if x][:7]
        size = 24 if len(b) <= 4 else 20 if len(b) <= 6 else 17
        _text(s, b, 0.7, 1.55, 6.5 if has_img else 11.9, 5.3, size, gray, bullets=True)
        if has_img:
            _picture(s, img, 7.5, 1.55, 5.3, 5.1)
        _text(s, footer, 0.6, 7.0, 8, 0.4, 11, light)
        _text(s, str(no), 12.0, 7.0, 0.8, 0.4, 11, light, align=PP_ALIGN.RIGHT)
        _notes(s, sl.get("notes", ""))

    s = prs.slides.add_slide(blank)  # 정리
    _rect(s, 0, 0, W, H, dark)
    _text(s, "핵심 정리", 0.8, 0.7, 11.7, 1.0, 34, white, True)
    _rect(s, 0.8, 1.7, 2.4, 0.07, accent)
    _text(s, (outline.get("summary") or [sl["title"] for sl in slides[:4]])[:5], 0.8, 2.0, 11.7, 4.3, 24, white, bullets=True)
    _text(s, "질문 있으신가요?  Q & A", 0.8, 6.4, 11.7, 0.7, 20, RGBColor(0xDD, 0xDD, 0xDD))
    _notes(s, outline.get("closing", "오늘 내용을 세 줄로 다시 정리하고 질문을 받습니다."))

    if sources:
        s = prs.slides.add_slide(blank)
        _head(s, "참고 자료", dark, accent, white)
        _text(s, [f"[{i}] {x['title'][:60]} — {x['url'][:70]}" for i, x in enumerate(sources[:10], 1)],
              0.7, 1.5, 11.9, 5.5, 13, gray)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(path))
    return path


def inspect(path):
    """자가 검수용: 슬라이드별 (제목, 글머리 목록, 노트, 그림 수)."""
    prs = Presentation(str(path))
    rows = []
    for s in prs.slides:
        texts = [sh.text_frame.text for sh in s.shapes if sh.has_text_frame and sh.text_frame.text.strip()]
        pics = sum(1 for sh in s.shapes if sh.shape_type == 13)
        notes = s.notes_slide.notes_text_frame.text if s.has_notes_slide else ""
        bullets = [ln[2:] for t in texts for ln in t.splitlines() if ln.startswith("• ")]
        rows.append({"title": texts[0] if texts else "", "bullets": bullets, "notes": notes, "pics": pics})
    return rows
