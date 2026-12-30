import os
import re
import unicodedata
from html import escape, unescape
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFError, TTFont
from reportlab.platypus import KeepTogether, LongTable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.platypus.tableofcontents import TableOfContents


INK = HexColor("#1C2535")
MUTED = HexColor("#59657A")
ACCENT = "#3156A5"
BLUE = HexColor(ACCENT)
LINE = HexColor("#DFE5EE")
PALE = HexColor("#F3F6FC")
ROW = HexColor("#F7F8FB")
REGULAR = "MeetingRegular"
BOLD = "MeetingBold"
MARGIN = 55
BUNDLED_FONT = Path(__file__).with_name("fonts") / "NotoSansSC-Meeting.ttc"
LINK = re.compile(r"\[([^]\n]+)\]\(([^)\n]+)\)")
NUMBERED = re.compile(r"^(\d+)\.\s+(.+)$")
POINT_LABEL = re.compile(r"^([^：:\[\]\n]{2,14})([：:])\s*(.+)$")


class MinutesDocument(SimpleDocTemplate):
    def afterFlowable(self, flowable) -> None:
        entry = getattr(flowable, "agenda_entry", None)
        if entry:
            key, title, label = entry
            self.canv.addOutlineEntry(title, key)
            self.notify("TOCEntry", (0, label, self.page, key))


def register_fonts() -> None:
    configured = os.getenv("FEISHU_PDF_FONT", "").strip()
    if configured:
        font = Path(configured).expanduser()
        choices = [(font, 0, font, 0)]
    else:
        choices = [
            (BUNDLED_FONT, 0, BUNDLED_FONT, 1),
            (Path("/System/Library/Fonts/STHeiti Light.ttc"), 1, Path("/System/Library/Fonts/STHeiti Medium.ttc"), 1),
            (Path("C:/Windows/Fonts/msyh.ttc"), 0, Path("C:/Windows/Fonts/msyhbd.ttc"), 0),
            (Path("/usr/share/fonts/truetype/noto/NotoSansSC-Regular.ttf"), 0,
             Path("/usr/share/fonts/truetype/noto/NotoSansSC-Bold.ttf"), 0),
        ]
    for regular, regular_index, bold, bold_index in choices:
        if not regular.is_file():
            continue
        try:
            face = TTFont(REGULAR, str(regular), subfontIndex=regular_index)
            if not all(ord(char) in face.face.charToGlyph for char in "会议纪要"):
                continue
            if not bold.is_file():
                bold, bold_index = regular, regular_index
            emphasis = TTFont(BOLD, str(bold), subfontIndex=bold_index)
        except (TTFError, OSError):
            continue
        pdfmetrics.registerFont(face)
        pdfmetrics.registerFont(emphasis)
        return
    raise ValueError("未找到可嵌入的中文字体，请在组件 .env 中配置 FEISHU_PDF_FONT 为中文 TTF 或 TTC 路径")


def styles() -> dict[str, ParagraphStyle]:
    base = ParagraphStyle("会议纪要正文", fontName=REGULAR, fontSize=10.8, leading=16.8,
                          textColor=INK, wordWrap="CJK", spaceAfter=3.3)
    return {
        "body": base,
        "eyebrow": ParagraphStyle("纪要标识", parent=base, fontName=BOLD, textColor=BLUE,
                                   fontSize=9.5, leading=14, spaceAfter=10),
        "title": ParagraphStyle("纪要标题", parent=base, fontName=BOLD, fontSize=25, leading=35,
                                spaceAfter=14, keepWithNext=True),
        "section": ParagraphStyle("章节", parent=base, fontName=BOLD, fontSize=15.5,
                                   leading=23, spaceBefore=14, spaceAfter=8, keepWithNext=True),
        "topic": ParagraphStyle("议题", parent=base, fontName=BOLD, fontSize=12.7, leading=19,
                                 spaceBefore=9, spaceAfter=5, keepWithNext=True),
        "topic_body": ParagraphStyle("议题正文", parent=base, leading=18, spaceAfter=8,
                                      allowWidows=0, allowOrphans=0),
        "bullet": ParagraphStyle("要点", parent=base, leftIndent=15, bulletIndent=2,
                                  bulletColor=BLUE, bulletFontName=REGULAR, bulletFontSize=7.5,
                                  allowWidows=0, allowOrphans=0),
        "small": ParagraphStyle("辅助文字", parent=base, fontSize=9.2, leading=15, textColor=MUTED, spaceAfter=0),
        "cell": ParagraphStyle("表格", parent=base, fontSize=10.2, leading=16, spaceAfter=0),
        "agenda": ParagraphStyle("目录", parent=base, fontSize=10.5, leading=15, rightIndent=32, spaceAfter=0),
        "summary": ParagraphStyle("会议概览", parent=base, leading=18.8, spaceAfter=0),
        "task": ParagraphStyle("核心待办", parent=base, fontName=BOLD, fontSize=10.7, leading=17,
                                spaceAfter=4),
        "table_head": ParagraphStyle("表头", parent=base, fontName=BOLD, fontSize=10, leading=16,
                                     textColor=INK, spaceAfter=0),
    }


def plain_text(value: str) -> str:
    text = unescape(re.sub(r"\\([\\|`*_\[\]<>])", r"\1", value.strip()))
    glyphs = pdfmetrics.getFont(REGULAR).face.charToGlyph
    return "".join(char for char in text if ord(char) in glyphs or not unicodedata.category(char).startswith("S"))


def online_url(value: str) -> str:
    parsed = urlsplit(value)
    return value if parsed.scheme == "https" and parsed.hostname and not parsed.username else ""


def inline_text(value: str, source_link: str = "") -> str:
    result = []
    cursor = 0
    for match in LINK.finditer(value):
        result.append(escape(plain_text(value[cursor:match.start()])))
        label = plain_text(match[1])
        link = online_url(match[2])
        if label == "查看本地逐字稿" and source_link:
            label, link = "在飞书中查看逐字稿", source_link
        if link:
            result.append(f'<link href="{escape(link, quote=True)}" color="{ACCENT}">{escape(label)}</link>')
        else:
            result.append(escape(label))
        cursor = match.end()
    result.append(escape(plain_text(value[cursor:])))
    return "".join(result)


def read_minutes(source: Path) -> tuple[str, dict[str, str], list[tuple[str, list[str]]]]:
    lines = source.read_text(encoding="utf-8-sig").splitlines()
    if not lines or not lines[0].startswith("# "):
        raise ValueError("请传入以一级标题开头的会议纪要 Markdown")
    title = lines[0][2:].removeprefix("智能纪要 · ").strip()
    metadata = {}
    sections = []
    for line in lines[1:]:
        if line.startswith("## "):
            sections.append((line[3:], []))
        elif sections:
            sections[-1][1].append(line)
        elif match := re.fullmatch(r"- \*\*([^*]+)\*\*\s+(.+)", line):
            metadata[match[1]] = match[2]
    return title, metadata, sections


def metadata_panel(metadata: dict[str, str], width: float, style: dict) -> list:
    highlights = [(key, metadata[key]) for key in ("妙记开始时间", "录制时长", "妙记所有者") if key in metadata]
    if not highlights:
        return []
    cards = Table([[Paragraph(f'<font color="#59657A">{escape(key)}</font><br/>'
                             f'<font name="{BOLD}">{inline_text(value)}</font>',
                             style["cell"]) for key, value in highlights]], colWidths=[width / len(highlights)] * len(highlights))
    cards.setStyle(TableStyle([("LINEABOVE", (0, 0), (-1, 0), 0.65, LINE),
                               ("LINEBELOW", (0, -1), (-1, -1), 0.65, LINE),
                               ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                               ("LEFTPADDING", (0, 0), (-1, -1), 0), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story = [cards, Spacer(1, 9)]
    for key, value in metadata.items():
        if key not in ("会议主题", "多维表格主题") and key not in dict(highlights):
            story.append(Paragraph(f"{escape(key)}　{inline_text(value)}", style["small"]))
    return story


def agenda_contents(style: dict) -> TableOfContents:
    return TableOfContents(levelStyles=[style["agenda"]], dotsMinLevel=-1, tableStyle=TableStyle([
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
    ]))


def overview_panel(value: str, width: float, style: dict) -> Table:
    table = Table([[Paragraph(inline_text(value), style["summary"])]], colWidths=[width])
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), PALE),
                               ("LINEBEFORE", (0, 0), (0, -1), 2, BLUE),
                               ("LEFTPADDING", (0, 0), (-1, -1), 12), ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                               ("TOPPADDING", (0, 0), (-1, -1), 10), ("BOTTOMPADDING", (0, 0), (-1, -1), 10)]))
    return table


def labeled_text(value: str, origin: str) -> str:
    label = POINT_LABEL.fullmatch(value)
    if label:
        lead, colon, content = label.groups()
        return f'<font name="{BOLD}">{inline_text(lead + colon)}</font>{inline_text(content, origin)}'
    return inline_text(value, origin)


def format_table(lines: list[str], width: float, style: dict) -> list:
    rows = [re.split(r"(?<!\\)\|", line.strip().removeprefix("|").removesuffix("|")) for line in lines]
    rows = [row for row in rows if not all(re.fullmatch(r"\s*:?-+:?\s*", cell) for cell in row)]
    if not rows or any(len(row) != len(rows[0]) for row in rows):
        raise ValueError("待办表格的列数不一致")
    headings = tuple(cell.strip() for cell in rows[0])
    if headings in (("事项", "负责方", "完成时间"), ("事项", "负责人", "完成时间")):
        cards = []
        for number, (task, owner, deadline) in enumerate(rows[1:], start=1):
            details = "&nbsp;&nbsp;&nbsp;&nbsp;".join(
                f'<font name="{BOLD}">{label}</font>&nbsp;&nbsp;{inline_text(value)}'
                for label, value in (("负责方", owner), ("完成时间", deadline)) if value.strip()
            )
            content = [Paragraph(inline_text(task), style["task"])]
            if details:
                content.append(Paragraph(details, style["small"]))
            card = Table([[Paragraph(f"{number:02d}", style["eyebrow"]), content]],
                         colWidths=[30, width - 30], splitInRow=1)
            card.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                      ("LINEABOVE", (0, 0), (-1, 0), 0.55, LINE),
                                      ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                      ("TOPPADDING", (0, 0), (-1, -1), 9),
                                      ("BOTTOMPADDING", (0, 0), (-1, -1), 9)]))
            cards.append(card)
        return cards
    columns = [0.59, 0.205, 0.205] if len(rows[0]) == 3 else [1 / len(rows[0])] * len(rows[0])
    data = [[Paragraph(inline_text(cell), style["table_head" if i == 0 else "cell"]) for cell in row]
            for i, row in enumerate(rows)]
    table = LongTable(data, colWidths=[width * value for value in columns], repeatRows=1, splitInRow=1)
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), PALE),
                               ("ROWBACKGROUNDS", (0, 1), (-1, -1), [white, ROW]),
                               ("LINEBELOW", (0, 1), (-1, -1), 0.5, LINE),
                               ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                               ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    return [table]


def render_pdf(source: Path, output: Path | None = None) -> Path:
    source = source.expanduser().resolve()
    destination = (output or source.with_suffix(".pdf")).expanduser().resolve()
    if source.suffix.lower() != ".md" or destination.suffix.lower() != ".pdf":
        raise ValueError("PDF 导出需要 .md 输入和 .pdf 输出路径")
    title, metadata, sections = read_minutes(source)
    register_fonts()
    style = styles()
    width = A4[0] - 2 * MARGIN - 12
    numbered_topics = any(line.startswith("### ") and NUMBERED.fullmatch(line[4:])
                          for _, lines in sections for line in lines)
    origin = next((online_url(match[2]) for name, lines in sections if name == "相关链接"
                   for line in lines if (match := LINK.search(line)) and online_url(match[2])), "")
    story = [Paragraph("会议纪要", style["eyebrow"]), Paragraph(inline_text(title), style["title"])]
    story.extend(metadata_panel(metadata, width, style))

    for heading, lines in sections:
        section = Paragraph(inline_text(heading), style["section"])
        table_lines = [line for line in lines if line.startswith("|")]
        if heading == "核心工作内容（待办任务）" and 3 <= len(table_lines) <= 7 and not any(
                line.strip() and not line.startswith("|") for line in lines):
            story.append(KeepTogether([section, *format_table(table_lines, width, style)]))
            continue
        story.append(section)
        if heading == "会议主要议题目录" and numbered_topics:
            story.append(agenda_contents(style))
            continue
        if table_lines:
            story.extend(format_table(table_lines, width, style))
        show_overview = heading == "总结"
        in_topic = False
        for line in lines:
            if not line.strip() or line.startswith("|"):
                continue
            if line.startswith("### "):
                in_topic = True
                value = line[4:]
                match = NUMBERED.fullmatch(value)
                if match:
                    key = f"topic-{match[1]}"
                    label = f'<font color="{ACCENT}">{int(match[1]):02d}</font>&nbsp;&nbsp;{inline_text(match[2])}'
                    topic = Paragraph(f'<a name="{key}"/>{label}', style["topic"])
                    topic.agenda_entry = (key, plain_text(match[2]), label)
                    story.append(topic)
                else:
                    story.append(Paragraph(inline_text(value), style["topic"]))
            elif line.startswith("- "):
                story.append(Paragraph(labeled_text(line[2:], origin), style["bullet"], bulletText="•"))
            elif show_overview:
                story.append(overview_panel(line, width, style))
                story.append(Spacer(1, 5))
                show_overview = False
            elif in_topic:
                story.append(Paragraph(labeled_text(line, origin), style["topic_body"]))
            else:
                story.append(Paragraph(inline_text(line, origin), style["body"]))

    def decorate(canvas, document):
        canvas.saveState()
        if document.page == 1:
            canvas.setFillColor(BLUE)
            canvas.rect(MARGIN + 6, A4[1] - 34, 26, 2, stroke=0, fill=1)
        else:
            canvas.setStrokeColor(LINE)
            canvas.setLineWidth(0.45)
            canvas.line(MARGIN + 6, A4[1] - 34, A4[0] - MARGIN - 6, A4[1] - 34)
        canvas.setStrokeColor(LINE)
        canvas.setLineWidth(0.6)
        canvas.line(MARGIN + 6, 42, A4[0] - MARGIN - 6, 42)
        canvas.setFillColor(MUTED)
        canvas.setFont(REGULAR, 8.5)
        canvas.drawString(MARGIN + 6, 28, "会议纪要")
        canvas.drawRightString(A4[0] - MARGIN - 6, 28, f"第 {document.page} 页")
        canvas.restoreState()

    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent, prefix=".meeting-pdf-") as staging:
        pending = Path(staging) / destination.name
        document = MinutesDocument(str(pending), pagesize=A4, title=plain_text(title),
                                   topMargin=44, bottomMargin=53, leftMargin=MARGIN, rightMargin=MARGIN)
        document.multiBuild(story, onFirstPage=decorate, onLaterPages=decorate)
        pending.chmod(0o600)
        return pending.replace(destination)
