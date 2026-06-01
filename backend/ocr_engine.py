#!/usr/bin/env python3
"""UPS销售管理系统 - OCR引擎（PaddleOCR集成）
PDF扫描件兜底：当PyMuPDF无法提取文本时，转换为图片后OCR识别

支持：
  - 自动检测PaddleOCR是否可用（可选依赖）
  - PDF页面 → 图片转换（基于PyMuPDF/Pillow）
  - 中文OCR识别（PaddleOCR ch）
  - 回退机制：不可用时返回错误而非崩溃

用法：
    from ocr_engine import ocr_pdf, check_ocr_available

    if check_ocr_available():
        text = ocr_pdf('/path/to/scan.pdf')
    else:
        print("PaddleOCR未安装，跳过OCR兜底")
"""

import os
import sys
import logging

logger = logging.getLogger(__name__)

# ==================== 可用性检测 ====================

def check_ocr_available() -> bool:
    """检测PaddleOCR环境是否可用

    检查 paddlepaddle（深度学习框架）、paddleocr（OCR引擎）、
    PyMuPDF（PDF→图片）三个核心依赖是否可导入。

    全部可用才算「OCR可用」，任一缺失返回False。

    Returns:
        True 表示可执行OCR识别
    """
    try:
        import paddle  # noqa: F401
        import paddleocr  # noqa: F401
        import fitz  # noqa: F401
        return True
    except ImportError as e:
        logger.debug(f"OCR依赖缺失: {e}")
        return False
    except Exception as e:
        logger.warning(f"OCR环境检测异常: {e}")
        return False


def check_paddleocr_available() -> dict:
    """详细的PaddleOCR环境检测（返回各组件状态）

    Returns:
        {
            "available": True/False,
            "paddle": True/False,
            "paddleocr": True/False,
            "pillow": True/False,
            "error": "缺失依赖描述" or None
        }
    """
    result = {
        "available": False,
        "paddle": False,
        "paddleocr": False,
        "pillow": False,
        "error": None,
    }
    errors = []

    try:
        import paddle  # noqa: F401
        result["paddle"] = True
    except ImportError:
        errors.append("paddlepaddle未安装")

    try:
        import paddleocr  # noqa: F401
        result["paddleocr"] = True
    except ImportError:
        errors.append("paddleocr未安装")

    try:
        from PIL import Image  # noqa: F401
        result["pillow"] = True
    except ImportError:
        errors.append("Pillow未安装")

    result["available"] = all([result["paddle"], result["paddleocr"],
                               result["pillow"]])
    if errors:
        result["error"] = "；".join(errors)
    return result


# ==================== PDF → 图片 ====================

def pdf_to_images(pdf_path: str, dpi: int = 200) -> list:
    """将PDF文件的每一页转换为PIL Image对象（基于PyMuPDF）

    Args:
        pdf_path: PDF文件路径
        dpi: 输出图片DPI，默认200（平衡速度与识别精度）

    Returns:
        list[PIL.Image]: 每页一张图片

    Raises:
        FileNotFoundError: PDF文件不存在
        ValueError: 转换失败（PDF损坏等）
    """
    import fitz

    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"PDF文件不存在: {pdf_path}")

    try:
        doc = fitz.open(pdf_path)
    except Exception as e:
        raise ValueError(f"无法打开PDF文件: {e}")

    try:
        images = []
        zoom = dpi / 72.0  # PyMuPDF默认72 DPI
        for page in doc:
            mat = fitz.Matrix(zoom, zoom)
            pix = page.get_pixmap(matrix=mat, alpha=False)
            img_data = pix.tobytes("ppm")
            from PIL import Image
            import io
            img = Image.open(io.BytesIO(img_data))
            images.append(img)
        if not images:
            raise ValueError(f"PDF转换后无有效图片: {pdf_path}")
        return images
    finally:
        doc.close()


# ==================== OCR识别 ====================

_ocr_instance = None


def _get_ocr(lang: str = 'ch', use_angle_cls: bool = True):
    """获取或创建PaddleOCR单例（延迟初始化）

    使用单例模式避免重复加载模型（加载一次约3-5秒）。

    Args:
        lang: 语言，默认'ch'（中文）
        use_angle_cls: 是否启用文本方向分类

    Returns:
        PaddleOCR实例

    Raises:
        ImportError: paddleocr未安装
    """
    global _ocr_instance
    if _ocr_instance is None:
        from paddleocr import PaddleOCR
        # 禁用不必要的日志输出
        _ocr_instance = PaddleOCR(
            use_angle_cls=use_angle_cls,
            lang=lang,
            show_log=False,
            use_gpu=False,  # CPU模式，兼容性好
        )
    return _ocr_instance


def ocr_image(image, lang: str = 'ch') -> str:
    """对单张图片执行OCR识别

    Args:
        image: PIL Image对象 或 图片文件路径
        lang: 识别语言，默认'ch'

    Returns:
        识别出的文本（按行拼接，\n分隔）
    """
    ocr = _get_ocr(lang)
    try:
        result = ocr.ocr(image, cls=True)
    except Exception as e:
        raise RuntimeError(f"OCR识别失败: {e}")

    if not result:
        return ""

    lines = []
    for page_result in result:
        if not page_result:
            continue
        for line_info in page_result:
            # line_info[0] = 坐标 [[x1,y1],[x2,y2],[x3,y3],[x4,y4]]
            # line_info[1] = (文本, 置信度)
            text, confidence = line_info[1]
            if confidence >= 0.5:  # 置信度阈值
                lines.append(text)

    return "\n".join(lines)


def ocr_pdf(pdf_path: str, lang: str = 'ch', dpi: int = 200) -> str:
    """对PDF文件执行完整OCR识别（每页→图片→OCR→合并文本）

    这是OCR兜底的主入口。

    Args:
        pdf_path: PDF文件路径
        lang: 识别语言，默认'ch'（中文）
        dpi: 图片DPI，默认200

    Returns:
        OCR识别出的完整文本（多页用换行分隔）

    Raises:
        FileNotFoundError: PDF文件不存在
        ImportError: PaddleOCR依赖未安装
        RuntimeError: OCR执行失败
        ValueError: PDF损坏
    """
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"PDF文件不存在: {pdf_path}")

    if not check_ocr_available():
        raise ImportError(
            "PaddleOCR环境不完整。请安装依赖:\n"
            "  pip install paddlepaddle paddleocr\n"
        )

    # 1. PDF转图片
    images = pdf_to_images(pdf_path, dpi=dpi)

    # 2. 逐页OCR
    all_text_parts = []
    for page_num, img in enumerate(images, 1):
        try:
            page_text = ocr_image(img, lang=lang)
            if page_text.strip():
                all_text_parts.append(page_text)
        except Exception as e:
            logger.warning(f"第{page_num}页OCR失败: {e}")
            # 单页失败不阻塞整体

    result = "\n\n".join(all_text_parts)
    if not result.strip():
        raise ValueError(f"OCR未能从PDF中识别到文本: {pdf_path}")

    return result


# ==================== 自测入口 ====================
if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print(f"用法: {sys.argv[0]} <pdf_path> [lang]")
        print(f"示例: {sys.argv[0]} ~/扫描件.pdf ch")
        sys.exit(1)

    pdf = sys.argv[1]
    lang = sys.argv[2] if len(sys.argv) > 2 else 'ch'

    status = check_paddleocr_available()
    print(f"OCR可用: {status['available']}")
    for k, v in status.items():
        if k != 'available':
            print(f"  {k}: {v}")

    if not status['available']:
        print(f"\n❌ OCR不可用: {status['error']}")
        print("请先安装依赖:")
        print("  pip install paddlepaddle paddleocr")
        sys.exit(1)

    print(f"\n正在OCR识别: {pdf} (lang={lang})...")
    try:
        text = ocr_pdf(pdf, lang=lang)
        print(f"\n✅ OCR完成，共 {len(text)} 字符")
        print("=" * 40)
        print(text[:2000])
        if len(text) > 2000:
            print(f"\n... (已截断，共{len(text)}字符)")
    except Exception as e:
        print(f"\n❌ OCR失败: {e}")
        sys.exit(1)
