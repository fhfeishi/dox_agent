"""Watermarks for everything that leaves the server.

Three layers, orthogonal (design §7): the attribute mark (`保密`) follows the document, the
responsibility mark follows the action, and the credential mark follows the grant. They are baked
in on the server; the browser never receives an unmarked original.
"""

import io
import threading
from datetime import UTC, datetime
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from .model import DEPARTMENTS, SECTIONS, Profile

# 字体按平台找：Linux 用文泉驿/思源，Windows 用系统自带的黑体与宋体。
# PDF 里只有 glyf 轮廓的字体能内嵌；思源是 CFF，只能给 PIL 用，所以黑体单独取一个 glyf 字体。
_HEI_CANDIDATES = (
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/msyh.ttc",
)
_SANS_CANDIDATES = (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
) + _HEI_CANDIDATES
_SERIF_CANDIDATES = (
    "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
    "C:/Windows/Fonts/simsun.ttc",
    "C:/Windows/Fonts/simkai.ttf",
)


def _first_present(candidates: tuple[str, ...]) -> str:
    """取第一个真实存在的字体文件；都不在时返回第一个，让调用方按缺失处理。"""
    for path in candidates:
        if Path(path).exists():
            return path
    return candidates[0]


CJK_FONT = _first_present(_SANS_CANDIDATES)
SERIF_FONT = _first_present(_SERIF_CANDIDATES)
VECTOR_HEI = _first_present(_HEI_CANDIDATES)
# 保密层的默认值（2026-12-04 起可配，见 DEFAULT_CLASSIFIED）。这三个常量保留为「默认值是什么」
# 的可读来源，实际取值一律走 normalize_classified()。
SECRET_TEXT = "保密"
SECRET_COLOR = (190, 60, 50)
SECRET_ALPHA = 0.10

# 样式：一套取值同时驱动 PIL（页图）与 reportlab（PDF），两边看起来必须是同一张水印。
# 字体只给“能不能内嵌”影响：PDF 需要 glyf 轮廓，所以黑体走文泉驿、宋体走 CID 的 STSong。
# 加新字体的步骤见同目录 FONTS.md（放文件 → 登记 → 注册 → 前端加选项 → 跑测试）。
FONT_CHOICES = {
    "hei": {"label": "黑体", "raster": VECTOR_HEI, "vector": "Hei", "cid": None},
    "song": {"label": "宋体", "raster": SERIF_FONT, "vector": "STSong-Light", "cid": "STSong-Light"},
}
# 深浅是给人看的词，落到灰度值（0=纯黑，1=白）。
SHADE_CHOICES = {
    "deep": {"label": "很黑", "gray": 0.15, "alpha": 0.22},
    "ink": {"label": "黑色", "gray": 0.30, "alpha": 0.18},
    "gray": {"label": "灰色", "gray": 0.55, "alpha": 0.16},
    "light": {"label": "浅灰", "gray": 0.72, "alpha": 0.14},
}
SIZE_RANGE = (6.0, 48.0)
ANGLE_RANGE = (0, 90)
DEFAULT_STYLE = {"font": "hei", "size": 12.0, "angle": 30, "shade": "gray", "gap": 1.0}

# 三类水印各自的默认值（设计 §7.7，2026-12-04）：三块独立配置，不是一套模板加两个硬编码常量。
# 个人层用 template + style；查阅层决定是否附授权起止与日期格式；保密层决定文案、颜色、字号倍数。
DEFAULT_GRANT = {"enabled": True, "date_format": "%Y.%m.%d", "separator": " · "}
DEFAULT_CLASSIFIED = {"text": "保密", "color": [190, 60, 50], "scale": 2.4, "alpha": 0.10, "angle_offset": 15}


def normalize_grant(value: dict | None) -> dict:
    """查阅水印配置：缺字段用默认，格式串只接受 strftime 的白名单字符。"""
    out = dict(DEFAULT_GRANT)
    for key, item in (value or {}).items():
        if key == "enabled":
            out[key] = bool(item)
        elif key == "date_format":
            text = str(item or "")
            # 只允许日期占位符，防止把任意字符串塞进 strftime。
            if text and set(text) <= set("%Ymd./-"):
                out[key] = text
        elif key == "separator":
            out[key] = str(item or "")[:8]
    return out


def normalize_classified(value: dict | None) -> dict:
    """保密水印配置：颜色三元组夹到 0–255，倍数与透明度夹到合理区间。"""
    out = {**DEFAULT_CLASSIFIED, "color": list(DEFAULT_CLASSIFIED["color"])}
    for key, item in (value or {}).items():
        if key == "text":
            out[key] = (str(item or "").strip() or DEFAULT_CLASSIFIED["text"])[:20]
        elif key == "color" and isinstance(item, list) and len(item) == 3:
            out[key] = [max(0, min(255, int(part))) for part in item]
        elif key == "scale":
            out[key] = max(1.0, min(6.0, float(item)))
        elif key == "alpha":
            out[key] = max(0.02, min(0.5, float(item)))
        elif key == "angle_offset":
            out[key] = max(-45, min(45, int(item)))
    return out


def normalize_style(style: dict | None) -> dict:
    """把界面传来的值收进合法区间；坏值退回默认，绝不让导出因为样式崩掉。"""
    merged = {**DEFAULT_STYLE, **(style or {})}
    font = merged.get("font") if merged.get("font") in FONT_CHOICES else DEFAULT_STYLE["font"]
    shade = merged.get("shade") if merged.get("shade") in SHADE_CHOICES else DEFAULT_STYLE["shade"]
    def clamp(value, low, high, fallback):
        try:
            number = float(value)
        except (TypeError, ValueError):
            return fallback
        return max(low, min(high, number))
    return {"font": font,
            "size": round(clamp(merged.get("size"), *SIZE_RANGE, DEFAULT_STYLE["size"]), 1),
            "angle": int(clamp(merged.get("angle"), *ANGLE_RANGE, DEFAULT_STYLE["angle"])),
            "shade": shade,
            "gap": round(clamp(merged.get("gap"), 0.6, 3.0, 1.0), 2)}


def department_name(profile: Profile) -> str:
    return DEPARTMENTS.get(profile.department_id or "", "全所")


def section_name(profile: Profile) -> str:
    for section_id, name, _ in SECTIONS.get(profile.department_id or "", []):
        if section_id == profile.section_id:
            return name
    return "未分配科室"


DEFAULT_TEMPLATE = "{部门}-{科室}-{账户}"
# 中文占位符是给“只会敲中文”的人准备的；英文旧写法继续认，避免老配置失效。
PLACEHOLDERS = {
    "部门": "department", "科室": "section", "账户": "username", "日期": "date",
    "department": "department", "section": "section", "username": "username", "date": "date",
}


def template_fields(template: str) -> set[str]:
    """模板里用到的占位符（中文或英文）。"""
    import re
    return {name for name in re.findall(r"\{([^{}]+)\}", template or "") if name in PLACEHOLDERS}


def render_template(template: str, profile: Profile, *, when: float | None = None) -> str:
    """把模板变成一行水印文字。没有占位符就当纯文字，领导可以直接写中文。"""
    import re
    from datetime import datetime
    values = {"department": department_name(profile), "section": section_name(profile),
              "username": profile.username,
              "日期": datetime.fromtimestamp(when or datetime.now().timestamp()).strftime("%Y.%m.%d")}
    values["date"] = values["日期"]

    def swap(match: re.Match) -> str:
        key = match.group(1)
        if key in PLACEHOLDERS:
            return values[PLACEHOLDERS[key]]
        if key in values:
            return values[key]
        return match.group(0)

    text = re.sub(r"\{([^{}]+)\}", swap, template or "")
    return text.strip()


def identity(profile: Profile, template: str = DEFAULT_TEMPLATE) -> str:
    """责任水印：模板由 sys 在水印面板统一设置；没有占位符时就是一段固定中文。"""
    if profile.is_admin and template_fields(template):
        return f"全所-{profile.username}"  # 三员没有部门科室，用“全所-账户”更准确
    return render_template(template, profile) or f"{department_name(profile)}-{section_name(profile)}-{profile.username}"


def credential(profile: Profile, until: float | None, template: str = DEFAULT_TEMPLATE,
               config: dict | None = None) -> str:
    """身份 + 授权起止; used when the read is covered by a grant.

    起止格式与分隔符可配（设计 §7.7）。关闭时退回纯身份水印——这是管理员的明确选择，
    不是漏加。
    """
    if not until:
        return identity(profile, template)
    grant = normalize_grant(config)
    if not grant["enabled"]:
        return identity(profile, template)
    end = datetime.fromtimestamp(until, UTC).strftime(grant["date_format"])
    start = datetime.now(UTC).strftime(grant["date_format"])
    return f"{identity(profile)}{grant['separator']}{start}-{end}"


def _font(size: float, *, font: str = "hei") -> ImageFont.FreeTypeFont:
    """取一个能画中文的字体。三层退让：所选字体 → 黑体 → 系统里任意一个存在的候选。"""
    path = FONT_CHOICES.get(font, FONT_CHOICES["hei"])["raster"]
    for candidate in (path, VECTOR_HEI, CJK_FONT):
        try:
            return ImageFont.truetype(candidate, int(round(size)))
        except OSError:
            continue
    # 一个中文字体都没有时不让导出崩掉：退回 PIL 内置位图字体，水印退化为拉丁字符宽度。
    return ImageFont.load_default(size=int(round(size)))


def _style_fill(shade: str) -> tuple[tuple[int, int, int], int]:
    choice = SHADE_CHOICES.get(shade, SHADE_CHOICES["gray"])
    gray = int(round(255 * choice["gray"]))
    return (gray, gray, gray), int(round(255 * choice["alpha"]))


def _user_layer(size: tuple[int, int], text: str, style: dict | None = None) -> Image.Image:
    """按 style 平铺身份水印：字号、角度、字体、深浅、疏密都是可调项。

    步长跟着实测文字宽度走，长部门名不会叠成一团；gap 只做整体疏密，不改字宽。
    """
    style = normalize_style(style)
    width, height = size
    layer = Image.new("RGBA", size, (255, 255, 255, 0))
    draw = ImageDraw.Draw(layer)
    # 页图按 A4 宽度缩放：同一条设置在小图和整页上看起来一样大。
    scale = max(0.6, width / 794.0)
    font = _font(style["size"] * scale, font=style["font"])
    color, alpha = _style_fill(style["shade"])
    box = draw.textbbox((0, 0), text, font=font)
    text_w, text_h = max(1, box[2] - box[0]), max(1, box[3] - box[1])
    # 沿文字方向：一行接一行，只留 gap 的余量；垂直方向：整块留白，太密会糊住正文。
    step_x = text_w + 60 * style["gap"]
    step_y = max(text_h * 5.0, 44) * style["gap"]
    for y in range(-text_h, height + int(step_y), int(step_y)):
        for x in range(-text_w, width + int(step_x), int(step_x)):
            draw.text((x, y), text, font=font, fill=(*color, alpha))
    return _rotate_cover(layer, style["angle"])


def _secret_layer(size: tuple[int, int], style: dict | None = None,
                  config: dict | None = None) -> Image.Image:
    """保密层跟身份层用同一套字体与角度，颜色与字号倍数可配（默认红、2.4 倍）。"""
    style = normalize_style(style)
    secret = normalize_classified(config)
    width, height = size
    layer = Image.new("RGBA", size, (255, 255, 255, 0))
    draw = ImageDraw.Draw(layer)
    scale = max(0.6, width / 794.0)
    font = _font(style["size"] * scale * secret["scale"], font=style["font"])
    box = draw.textbbox((0, 0), secret["text"], font=font)
    text_w, text_h = box[2] - box[0], box[3] - box[1]
    for y in range(int(-text_h * 0.5), height, max(int(text_h * 2.2), 1)):
        for x in range(int(-text_w * 0.4), width, max(int(text_w * 1.7), 1)):
            draw.text((x, y), secret["text"], font=font,
                      fill=(*secret["color"], int(255 * secret["alpha"])))
    return _rotate_cover(layer, style["angle"] + secret["angle_offset"])


def _rotate_cover(layer: Image.Image, angle: int) -> Image.Image:
    """旋转后裁回原尺寸：expand=False 在大角度时会把整片水印转出画布，等于没加。"""
    if not angle:
        return layer
    turned = layer.rotate(angle, resample=Image.BICUBIC, expand=True)
    left = (turned.width - layer.width) // 2
    top = (turned.height - layer.height) // 2
    return turned.crop((left, top, left + layer.width, top + layer.height))


def stamp_image(image: Image.Image, *, profile: Profile, until: float | None = None,
                classified: bool = False, template: str = DEFAULT_TEMPLATE,
                style: dict | None = None, grant: dict | None = None,
                classified_config: dict | None = None) -> Image.Image:
    """Attribute + credential/responsibility layers on one page image."""
    style = normalize_style(style)
    canvas_image = image.convert("RGBA")
    if classified:
        canvas_image = Image.alpha_composite(
            canvas_image, _secret_layer(canvas_image.size, style, classified_config))
    text = credential(profile, until, template, grant) if until else identity(profile, template)
    return Image.alpha_composite(canvas_image,
                                 _user_layer(canvas_image.size, text, style)).convert("RGB")


# pypdfium2 不是线程安全的：两个请求同时渲染会 double free 打崩整个进程（实测）。
# 渲染这一步串行化，代价是预览排队，换来的是服务不会挂。
_PDFIUM_LOCK = threading.Lock()


def render_page(pdf_bytes: bytes, page: int, *, profile: Profile, until: float | None = None,
                classified: bool = False, scale: float = 1.5, template: str = DEFAULT_TEMPLATE,
                marked: bool = True, style: dict | None = None, grant: dict | None = None,
                classified_config: dict | None = None) -> bytes:
    """One PDF page as a PNG; page is 1-based. ``marked=False`` is the admin's explicit preview choice."""
    with _PDFIUM_LOCK, pdfium.PdfDocument(pdf_bytes) as document:
        if page < 1 or page > len(document):
            raise ValueError("页码超出范围")
        bitmap = document[page - 1].render(scale=scale)
        image = bitmap.to_pil().convert("RGB")
    if marked:
        image = stamp_image(image, profile=profile, until=until, classified=classified,
                            template=template, style=style, grant=grant,
                            classified_config=classified_config)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


# reportlab 的字体表不是线程安全的：并发预览时边查边注册会直接把进程打崩（实测 exit 139）。
# 所以在导入时一次性注册好，之后只读。
_FONT_LOCK = threading.Lock()
_VECTOR_FONTS: dict[str, str] = {}


def _register_vector_fonts() -> None:
    with _FONT_LOCK:
        if _VECTOR_FONTS:
            return
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        try:
            pdfmetrics.registerFont(TTFont("Hei", VECTOR_HEI, subfontIndex=0))
            _VECTOR_FONTS["hei"] = "Hei"
        except Exception:  # 字体缺失时黑体也退回宋体，导出不能因为字体失败
            _VECTOR_FONTS["hei"] = "STSong-Light"
        _VECTOR_FONTS["song"] = "STSong-Light"


def _vector_font(font: str) -> str:
    """返回 PDF 里能用的字体名。宋体走 CID（不内嵌、体积小），黑体内嵌 glyf 字体。"""
    _register_vector_fonts()
    return _VECTOR_FONTS.get(font, _VECTOR_FONTS["hei"])


def stamp_pdf(pdf_bytes: bytes, *, profile: Profile, until: float | None = None,
              classified: bool = False, template: str = DEFAULT_TEMPLATE,
              style: dict | None = None, grant: dict | None = None,
              classified_config: dict | None = None) -> bytes:
    """Vector overlay: the text layer survives, so search and copy still work."""
    style = normalize_style(style)
    font = _vector_font(style["font"])
    shade = SHADE_CHOICES[style["shade"]]
    text = credential(profile, until, template, grant) if until else identity(profile, template)
    reader = PdfReader(io.BytesIO(pdf_bytes))
    writer = PdfWriter()
    for page in reader.pages:
        width = float(page.mediabox.width)
        height = float(page.mediabox.height)
        buffer = io.BytesIO()
        pdf = canvas.Canvas(buffer, pagesize=(width, height))
        if classified:
            secret = normalize_classified(classified_config)
            pdf.setFont(font, style["size"] * secret["scale"])
            pdf.setFillColorRGB(*(part / 255 for part in secret["color"]))
            pdf.setFillAlpha(secret["alpha"])
            for y in range(int(-height * 0.05), int(height), int(height * 0.36)):
                for x in range(int(-width * 0.12), int(width), int(width * 0.62)):
                    pdf.saveState()
                    pdf.translate(x, y)
                    pdf.rotate(style["angle"] + secret["angle_offset"])
                    pdf.drawString(0, 0, secret["text"])
                    pdf.restoreState()
        size = style["size"]
        text_w = float(pdfmetrics.stringWidth(text, font, size))
        # 字号由人定，但字太长时按页宽自动收一点，避免一行顶出纸外。
        while text_w > width * 0.92 and size > 6:
            size -= 0.5
            text_w = float(pdfmetrics.stringWidth(text, font, size))
        step_x = text_w + 60 * style["gap"]
        step_y = max(size * 5.0, 44) * style["gap"]
        pdf.setFont(font, size)
        pdf.setFillGray(shade["gray"], shade["alpha"])
        for y in range(-40, int(height) + int(step_y), int(step_y)):
            for x in range(int(-text_w), int(width + step_x), int(step_x)):
                pdf.saveState()
                pdf.translate(x, y)
                pdf.rotate(style["angle"])
                pdf.drawString(0, 0, text)
                pdf.restoreState()
        pdf.save()
        buffer.seek(0)
        page.merge_page(PdfReader(buffer).pages[0])
        writer.add_page(page)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def stamp_any(data: bytes, suffix: str, *, profile: Profile, until: float | None = None,
              classified: bool = False, template: str = DEFAULT_TEMPLATE,
              style: dict | None = None, grant: dict | None = None,
              classified_config: dict | None = None) -> bytes:
    """Images get the raster layers; anything else must already be a PDF to be stamped."""
    if suffix in {".png", ".jpg", ".jpeg", ".webp"}:
        with Image.open(io.BytesIO(data)) as picture:
            stamped = stamp_image(picture.convert("RGB"), profile=profile, until=until,
                                  classified=classified, template=template, style=style,
                                  grant=grant, classified_config=classified_config)
        buffer = io.BytesIO()
        stamped.save(buffer, format="PNG")
        return buffer.getvalue()
    if suffix == ".pdf":
        return stamp_pdf(data, profile=profile, until=until, classified=classified,
                         template=template, style=style)
    raise ValueError(f"unsupported suffix {suffix}")


# 导入即注册：第一次导出不该承担字体初始化的风险（见 _register_vector_fonts）。
_register_vector_fonts()
