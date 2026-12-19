"""Document Agent: turns other agents' verified outputs into a deck (.pptx) and a report (.md)."""

from __future__ import annotations

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Emu, Inches, Pt
from pydantic import BaseModel, Field

from ..llm import llm
from .base import WorkerContext, WorkerError, slug


class Slide(BaseModel):
    title: str
    bullets: list[str] = Field(description="3-6 concise bullets; keep numbers exact")
    notes: str = Field(default="", description="Speaker notes")


class Deck(BaseModel):
    title: str
    subtitle: str
    slides: list[Slide] = Field(description="3-7 content slides")
    report_markdown: str = Field(description="A complete markdown report of the same content, with a Sources section")


SYSTEM = """You are the Document Agent. Build a clear, factual deliverable ONLY from the provided agent results.
Never invent numbers, names, dates or statuses. If a result failed or is missing, state that explicitly
("Not available: ..."). Preserve source URLs in a final Sources section. Write in English unless the user asked
for another language."""

INK = RGBColor(0x14, 0x17, 0x1F)
ACCENT = RGBColor(0x2F, 0x6B, 0xFF)
MUTED = RGBColor(0x5B, 0x63, 0x73)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)


def _text(frame, text, size, color, bold=False):
    frame.clear()
    p = frame.paragraphs[0]
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    run.font.name = "Segoe UI"
    return p


def build_pptx(deck: Deck, path) -> None:
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]
    W, H = prs.slide_width, prs.slide_height

    s = prs.slides.add_slide(blank)
    bg = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, W, H)
    bg.fill.solid(); bg.fill.fore_color.rgb = INK; bg.line.fill.background()
    bar = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(3.05), Inches(1.2), Emu(60000))
    bar.fill.solid(); bar.fill.fore_color.rgb = ACCENT; bar.line.fill.background()
    tb = s.shapes.add_textbox(Inches(0.8), Inches(1.6), Inches(11.5), Inches(1.4))
    tb.text_frame.word_wrap = True
    _text(tb.text_frame, deck.title, 40, WHITE, bold=True)
    sb = s.shapes.add_textbox(Inches(0.8), Inches(3.3), Inches(11.5), Inches(1.0))
    sb.text_frame.word_wrap = True
    _text(sb.text_frame, deck.subtitle, 18, RGBColor(0xC9, 0xCF, 0xDB))
    ft = s.shapes.add_textbox(Inches(0.8), Inches(6.6), Inches(11.5), Inches(0.5))
    _text(ft.text_frame, "Prepared by Slipstream", 12, RGBColor(0x8A, 0x93, 0xA6))

    for i, sl in enumerate(deck.slides, 1):
        s = prs.slides.add_slide(blank)
        band = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Emu(110000), H)
        band.fill.solid(); band.fill.fore_color.rgb = ACCENT; band.line.fill.background()
        t = s.shapes.add_textbox(Inches(0.8), Inches(0.55), Inches(11.7), Inches(1.0))
        t.text_frame.word_wrap = True
        _text(t.text_frame, sl.title, 30, INK, bold=True)
        body = s.shapes.add_textbox(Inches(0.8), Inches(1.7), Inches(11.7), Inches(5.2))
        tf = body.text_frame
        tf.word_wrap = True
        for j, b in enumerate(sl.bullets[:7]):
            p = tf.paragraphs[0] if j == 0 else tf.add_paragraph()
            r = p.add_run()
            r.text = f"•  {b}"
            r.font.size = Pt(19)
            r.font.color.rgb = INK
            r.font.name = "Segoe UI"
            p.space_after = Pt(12)
        pn = s.shapes.add_textbox(Inches(12.2), Inches(6.9), Inches(0.9), Inches(0.4))
        _text(pn.text_frame, str(i + 1), 11, MUTED)
        if sl.notes:
            s.notes_slide.notes_text_frame.text = sl.notes
    prs.save(str(path))


async def run(ctx: WorkerContext) -> dict:
    digest = ctx.dep_digest(9000)
    if not ctx.dep_outputs():
        raise WorkerError("No completed agent results to build a document from.")
    ctx.op("Drafting the deliverable from verified results")
    deck = await llm.json(SYSTEM, f"User request: {ctx.task['instruction']}\nDocument brief: {ctx.instruction}\n\n"
                                  f"ABOUT THE USER:\n{ctx.brief[:2000]}\n\nAGENT RESULTS:\n{digest}", Deck, tier="smart", max_tokens=6000)
    ctx.op(f"Building deck: {len(deck.slides) + 1} slides")
    name = slug(deck.title)
    pptx_path = ctx.artifact_dir() / f"{name}.pptx"
    build_pptx(deck, pptx_path)
    md_path = ctx.artifact_dir() / f"{name}.md"
    md_path.write_text(deck.report_markdown, encoding="utf-8")
    ctx.tool("document.create_pptx", deck.title, str(pptx_path.name))
    pptx = ctx.add_artifact("pptx", pptx_path, f"{deck.title}.pptx")
    md = ctx.add_artifact("markdown", md_path, f"{deck.title}.md")
    return {"summary": f"Created “{deck.title}” ({len(deck.slides) + 1} slides) and a written report.",
            "title": deck.title, "files": [pptx, md], "outline": [s.title for s in deck.slides],
            "report_excerpt": deck.report_markdown[:1500]}
