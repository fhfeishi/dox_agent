# 水印字体：现在有哪几种，怎么加新的

## 现在能选的

| 选项 | 页图（PNG 预览） | PDF（导出） | 说明 |
|---|---|---|---|
| 黑体 | Linux `wqy-microhei.ttc` / Windows `simhei.ttf` | 内嵌同一个 ttf | 笔画均匀，默认 |
| 宋体 | Linux `NotoSansCJK-Regular.ttc` / Windows `simsun.ttc` | `STSong-Light`（CID，不内嵌） | 有衬线，正式文件 |

两处字体不是同一个文件，原因是 **PDF 只能内嵌 TrueType 轮廓（glyf）**：

- 系统里的思源（Noto CJK）是 CFF 轮廓，reportlab 报 `postscript outlines are not supported`，内嵌不了。
- 所以 PDF 里的黑体用文泉驿（glyf 轮廓），宋体走 CID 字体 `STSong-Light`——CID 不内嵌，
  靠阅读器自带的宋体，体积小、跨平台表现一致。
- 页图走 PIL，什么字体都能用，所以仍用思源。

## 字体路径按平台查找

`watermark.py` 顶部有三组候选列表，导入时各自取第一个**真实存在**的文件：

| 变量 | Linux | Windows |
|---|---|---|
| `VECTOR_HEI`（黑体，PDF 内嵌用） | `wqy-microhei.ttc` → `wqy-zenhei.ttc` | `simhei.ttf` → `msyh.ttc` |
| `CJK_FONT`（页图无衬线） | `NotoSansCJK-Regular.ttc` | `msyh.ttc` → `simhei.ttf` |
| `SERIF_FONT`（页图宋体） | `NotoSerifCJK-Regular.ttc` | `simsun.ttc` → `simkai.ttf` |

**加新字体时把 Windows 的候选一起写上**，否则在 Windows 上会退到别的字体甚至报
`OSError: cannot open resource`（2026-12-03 实测：只写 Linux 路径时 Windows 预览直接崩）。

## 加一种字体

以「楷体」为例，三步：

**1. 放字体文件进仓库**

```bash
mkdir -p assets/fonts
cp /path/to/YourKai.ttf assets/fonts/kai.ttf
# 字体文件要入库才会跟着部署走：确认 .gitignore 没有忽略 assets/fonts/
```

要求：

- 必须是 **`.ttf`（TrueType 轮廓）**。`.ttc` 需要指定 `subfontIndex`，`.otf` 若为 CFF 轮廓则
  只能给页图用、不能进 PDF。
- 必须同时覆盖中文和 ASCII（`保密`、`ABC123-` 都要有字形），否则水印里的英文会缺字。
- 体积：CJK 字体通常 10–20 MB。**只加真正需要的**，每个字体都会让仓库变大。

**2. 在 `watermark.py` 的 `FONT_CHOICES` 里登记**

```python
FONT_CHOICES = {
    "hei":  {"label": "黑体", "raster": VECTOR_HEI, "vector": "Hei", "cid": None},
    "song": {"label": "宋体", "raster": CJK_FONT,  "vector": "STSong-Light", "cid": "STSong-Light"},
    "kai":  {"label": "楷体", "raster": "assets/fonts/kai.ttf",
             "vector": "Kai", "cid": None},
}
```

- `raster`：页图用的路径，PIL 直接读。
- `vector`：PDF 里的字体名，自己起，注册时用。
- `cid`：只有用 CID 字体时才填，填了就表示“不内嵌”。

**3. 在 `_register_vector_fonts()` 里注册**

```python
try:
    pdfmetrics.registerFont(TTFont("Kai", "assets/fonts/kai.ttf", subfontIndex=0))
    _VECTOR_FONTS["kai"] = "Kai"
except Exception:
    _VECTOR_FONTS["kai"] = "STSong-Light"   # 字体缺失时退回宋体，导出不能因此失败
```

**4. 前端加进选项**

`frontend/src/access.ts` 的 `WATERMARK_FONTS` 加一行：

```ts
{ id: "kai", label: "楷体", hint: "手写感，适合通知类" },
```

**5. 验证**

```bash
.venv/bin/python -m pytest tests/test_access.py -k watermark -q
```

`test_watermark_pdf_keeps_the_text_layer_in_both_fonts` 会遍历 `FONT_CHOICES`——加了新字体
它自动覆盖，前提是你在测试的 `for font in (...)` 里补上名字。

## 已知限制

- **PDF 里没有真正的宋体字形**：`STSong-Light` 是 CID 字体，阅读器用自带的宋体渲染。文本层
  可复制、可搜索，但抽取出的字符依赖阅读器。
- **字体注册是全局状态**：reportlab 的字体表不是线程安全的，所以只在模块导入时注册一次
  （`_register_vector_fonts()` 末尾那行 `_register_vector_fonts()`），运行期只读。
- **页图与 PDF 的字重略有差别**：思源与文泉驿是两套字形，同一句话看起来不完全一样。要完全
  一致，就得给 PDF 找一个 glyf 轮廓的宋体。
