"""水印方案原型：三种载体各出一份样张，用来核对"明显但不影响阅读"。

    .venv/bin/python .logsdev/权限系统-design/watermark/prototype.py

产出到 out/：wm.pdf（矢量叠加，正文仍可搜索）、wm.docx（页眉 VML 斜水印）、
page.png（逐页渲染加栅格水印）、sheet.png（三种并排对照）。
"""
import io
import time
from pathlib import Path

import pypdfium2 as pdfium
from docx import Document
from docx.oxml import parse_xml
from docx.shared import Pt, RGBColor
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)

PDF_SRC = next((ROOT / ".knowledge/自然科学基金-AI与机器人自动化/source").glob("*.pdf"))
FONT_TTC = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"

# 水印文案：部门-科室-用户-日期，末段是本次取用的追溯码
LABEL = "AI与机器人自动化-感知与视觉-张三-20261130"
TRACE = "a3f91c"


def label_with_trace() -> str:
    return f"{LABEL} · {TRACE}"


# ---------- 1. PDF：矢量叠加，正文文字层不受影响 ----------
def watermark_pdf(src: Path, dst: Path, text: str) -> float:
    t0 = time.perf_counter()
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    reader = PdfReader(str(src))
    writer = PdfWriter()
    for page in reader.pages:
        width = float(page.mediabox.width)
        height = float(page.mediabox.height)
        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=(width, height))
        c.setFont("STSong-Light", 10.5)
        c.setFillGray(0.55, 0.13)  # 浅灰 + 13% 不透明度
        step_x, step_y = 210, 120
        for y in range(-60, int(height) + step_y, step_y):
            for x in range(-120, int(width) + step_x, step_x):
                c.saveState()
                c.translate(x, y)
                c.rotate(30)
                c.drawString(0, 0, text)
                c.restoreState()
        c.save()
        buf.seek(0)
        page.merge_page(PdfReader(buf).pages[0])
        writer.add_page(page)
    with dst.open("wb") as handle:
        writer.write(handle)
    return time.perf_counter() - t0


# ---------- 2. DOCX：页眉 VML 斜排文字 + 页脚一行浅灰 ----------
VML = '''<w:p {ns}>
  <w:r><w:rPr><w:noProof/></w:rPr><w:pict>
    <v:shapetype id="_x0000_t136" coordsize="21600,21600" o:spt="136" adj="10800"
      path="m@7,l@8,m@5,21600l@6,21600e">
      <v:formulas><v:f eqn="sum #0 0 10800"/><v:f eqn="prod #0 2 1"/><v:f eqn="sum 21600 0 @1"/>
      <v:f eqn="sum 0 0 @2"/><v:f eqn="sum 21600 0 @3"/><v:f eqn="if @0 @3 0"/>
      <v:f eqn="if @0 21600 @1"/><v:f eqn="if @0 0 @2"/><v:f eqn="if @0 @4 21600"/>
      <v:f eqn="mid @5 @6"/><v:f eqn="mid @8 @5"/><v:f eqn="mid @7 @8"/>
      <v:f eqn="mid @6 @7"/><v:f eqn="sum @6 0 @5"/></v:formulas>
      <v:path textpathok="t" o:connecttype="custom"
        o:connectlocs="@9,0;@10,10800;@11,21600;@12,10800" o:connectangles="270,180,90,0"/>
      <v:textpath on="t" fitshape="t"/>
    </v:shapetype>
    <v:shape id="WaterMark" o:spid="_x0000_s2049" type="#_x0000_t136"
      style="position:absolute;margin-left:0;margin-top:0;width:430pt;height:96pt;rotation:315;
      z-index:-251658752;mso-position-horizontal:center;mso-position-horizontal-relative:margin;
      mso-position-vertical:center;mso-position-vertical-relative:margin"
      fillcolor="#c9c9c9" stroked="f">
      <v:fill opacity=".5"/>
      <v:textpath style="font-family:&quot;宋体&quot;;font-size:1pt" string="{text}"/>
    </v:shape>
  </w:pict></w:r>
</w:p>'''

NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:v="urn:schemas-microsoft-com:vml" '
      'xmlns:o="urn:schemas-microsoft-com:office:office" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')


def watermark_docx(dst: Path, text: str) -> float:
    t0 = time.perf_counter()
    document = Document()
    section = document.sections[0]
    head = section.header.paragraphs[0]
    head.alignment = 1
    run = head.add_run("本文件带水印，仅供署名账户查阅")
    run.font.size = Pt(8)
    run.font.color.rgb = RGBColor(0x99, 0x99, 0x99)
    section.header._element.append(parse_xml(VML.format(ns=NS, text=text)))
    foot = section.footer.paragraphs[0]
    foot.alignment = 1
    mark = foot.add_run(text)
    mark.font.size = Pt(7.5)
    mark.font.color.rgb = RGBColor(0xAA, 0xAA, 0xAA)
    document.add_paragraph("正文标题")
    document.add_paragraph("正文段落：水印应覆盖整页且不影响阅读，页脚同时保留一行可复制的追溯信息。")
    document.save(dst)
    return time.perf_counter() - t0


# ---------- 3. 逐页图片：栅格水印（阅读器与 PNG 导出共用） ----------
def build_overlay(size: tuple[int, int], text: str, alpha: float = 0.13) -> Image.Image:
    width, height = size
    layer = Image.new("RGBA", size, (255, 255, 255, 0))
    draw = ImageDraw.Draw(layer)
    font = ImageFont.truetype(FONT_TTC, max(14, int(width / 70)))
    box = draw.textbbox((0, 0), text, font=font)
    tw, th = box[2] - box[0], box[3] - box[1]
    step_x, step_y = tw + 150, th + 210
    for y in range(-th, height + step_y, step_y):
        for x in range(-tw, width + step_x, step_x):
            draw.text((x, y), text, font=font, fill=(140, 140, 140, int(255 * alpha)))
    return layer.rotate(30, resample=Image.BICUBIC, expand=False)


def watermark_page(dst: Path, text: str, scale: float = 2) -> float:
    t0 = time.perf_counter()
    with pdfium.PdfDocument(str(PDF_SRC)) as pdf:
        base = pdf[0].render(scale=scale).to_pil().convert("RGB")
    overlay = build_overlay(base.size, text)
    Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB").save(dst)
    return time.perf_counter() - t0


def contact_sheet(pdf_png: Path, dst: Path) -> None:
    """三种载体并排，确认同一文案在不同载体上的一致观感。"""
    with pdfium.PdfDocument(str(OUT / "wm.pdf")) as pdf:
        vector = pdf[0].render(scale=1.4).to_pil().convert("RGB")
    raster = Image.open(pdf_png).convert("RGB")
    height = 900
    tiles = []
    for image in (vector, raster):
        ratio = height / image.height
        tiles.append(image.resize((int(image.width * ratio), height), Image.LANCZOS))
    width = sum(t.width for t in tiles) + 30 * (len(tiles) + 1)
    sheet = Image.new("RGB", (width, height + 60), (245, 247, 250))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(FONT_TTC, 22)
    x = 30
    for tile, caption in zip(tiles, ("PDF 矢量叠加（正文可搜索）", "逐页图片栅格水印")):
        sheet.paste(tile, (x, 50))
        draw.text((x, 14), caption, font=font, fill=(31, 49, 71))
        x += tile.width + 30
    sheet.save(dst)


if __name__ == "__main__":
    text = label_with_trace()
    print(f"样例：{PDF_SRC.name}")
    print(f"水印：{text}")
    print(f"PDF   {watermark_pdf(PDF_SRC, OUT / 'wm.pdf', text) * 1000:6.0f} ms  -> out/wm.pdf")
    print(f"DOCX  {watermark_docx(OUT / 'wm.docx', text) * 1000:6.0f} ms  -> out/wm.docx")
    print(f"PNG   {watermark_page(OUT / 'page.png', text) * 1000:6.0f} ms  -> out/page.png")
    contact_sheet(OUT / "page.png", OUT / "sheet.png")
    print("对照图 -> out/sheet.png")
