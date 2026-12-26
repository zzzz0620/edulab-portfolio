"""将结构化幻灯片内容导出为 PPTX，不依赖 HTTP 请求。"""

from io import BytesIO

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt


def generate_pptx_bytes(title, slides):
    """
    将幻灯片数据生成 PPTX 文件的二进制数据
    slides: 列表，每个元素包含 title, points 等
    """
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    for slide_data in slides:
        slide = prs.slides.add_slide(prs.slide_layouts[6])  # 空白布局
        # 标题
        title_box = slide.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12), Inches(1))
        tf = title_box.text_frame
        tf.text = slide_data.get('title', '')
        tf.paragraphs[0].font.size = Pt(44)
        tf.paragraphs[0].font.bold = True
        tf.paragraphs[0].alignment = PP_ALIGN.LEFT

        # 要点（最多显示前8条，分两列）
        points = slide_data.get('points', [])
        left = Inches(0.5)
        top = Inches(1.5)
        width = Inches(5.5)
        height = Inches(0.5)
        for i, point in enumerate(points[:8]):
            tb = slide.shapes.add_textbox(
                left + (i % 2) * Inches(6),
                top + (i // 2) * Inches(0.6),
                width, height
            )
            tf = tb.text_frame
            tf.text = point
            tf.paragraphs[0].font.size = Pt(18)
            tf.paragraphs[0].font.color.rgb = RGBColor(55, 55, 75)

    bio = BytesIO()
    prs.save(bio)
    bio.seek(0)
    return bio.read()
