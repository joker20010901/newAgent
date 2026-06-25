"""
图像处理工具模块
提供图像相关的处理功能
"""
from PIL import Image, ImageDraw, ImageFont
from typing import Tuple, List, Optional
import numpy as np
from pathlib import Path


def resize_image(
    image_path: str, max_width: int = 1920, max_height: int = 1080
) -> Image.Image:
    """调整图像大小，保持宽高比

    Args:
        image_path: 图像路径
        max_width: 最大宽度
        max_height: 最大高度

    Returns:
        调整后的PIL Image对象
    """
    img = Image.open(image_path)
    img.thumbnail((max_width, max_height), Image.Resampling.LANCZOS)
    return img


def crop_region(
    image_path: str, region: List[int], output_path: Optional[str] = None
) -> Image.Image:
    """裁剪图像区域

    Args:
        image_path: 图像路径
        region: 区域坐标 [x1, y1, x2, y2]
        output_path: 输出路径（可选）

    Returns:
        裁剪后的PIL Image对象
    """
    img = Image.open(image_path)
    cropped = img.crop(tuple(region))

    if output_path:
        cropped.save(output_path)

    return cropped


def draw_bbox(
    image_path: str,
    bboxes: List[List[int]],
    output_path: str,
    color: str = "red",
    width: int = 3,
) -> str:
    """在图像上绘制边界框

    Args:
        image_path: 图像路径
        bboxes: 边界框列表 [[x1, y1, x2, y2], ...]
        output_path: 输出路径
        color: 边界框颜色
        width: 边界框宽度

    Returns:
        输出文件路径
    """
    img = Image.open(image_path)
    draw = ImageDraw.Draw(img)

    for bbox in bboxes:
        draw.rectangle(bbox, outline=color, width=width)

    img.save(output_path)
    return output_path


def draw_points(
    image_path: str,
    points: List[Tuple[int, int]],
    output_path: str,
    color: str = "red",
    radius: int = 5,
) -> str:
    """在图像上绘制点

    Args:
        image_path: 图像路径
        points: 点坐标列表 [(x, y), ...]
        output_path: 输出路径
        color: 点颜色
        radius: 点半径

    Returns:
        输出文件路径
    """
    img = Image.open(image_path)
    draw = ImageDraw.Draw(img)

    for x, y in points:
        draw.ellipse(
            [x - radius, y - radius, x + radius, y + radius], fill=color, outline=color
        )

    img.save(output_path)
    return output_path


def add_text_annotation(
    image_path: str,
    text: str,
    position: Tuple[int, int],
    output_path: str,
    font_size: int = 20,
    color: str = "red",
) -> str:
    """在图像上添加文本标注

    Args:
        image_path: 图像路径
        text: 文本内容
        position: 文本位置 (x, y)
        output_path: 输出路径
        font_size: 字体大小
        color: 文本颜色

    Returns:
        输出文件路径
    """
    img = Image.open(image_path)
    draw = ImageDraw.Draw(img)

    try:
        # 尝试使用系统字体
        font = ImageFont.truetype("arial.ttf", font_size)
    except:
        # 使用默认字体
        font = ImageFont.load_default()

    draw.text(position, text, fill=color, font=font)
    img.save(output_path)
    return output_path


def image_to_base64(image_path: str) -> str:
    """将图像转换为base64编码

    Args:
        image_path: 图像路径

    Returns:
        base64编码字符串
    """
    import base64

    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def compare_images(image1_path: str, image2_path: str) -> float:
    """比较两张图像的相似度

    Args:
        image1_path: 图像1路径
        image2_path: 图像2路径

    Returns:
        相似度分数 (0-1)
    """
    img1 = Image.open(image1_path).convert("RGB")
    img2 = Image.open(image2_path).convert("RGB")

    # 调整到相同大小
    size = (256, 256)
    img1 = img1.resize(size)
    img2 = img2.resize(size)

    # 转换为numpy数组
    arr1 = np.array(img1)
    arr2 = np.array(img2)

    # 计算均方误差
    mse = np.mean((arr1 - arr2) ** 2)

    # 转换为相似度分数
    max_mse = 255**2
    similarity = 1 - (mse / max_mse)

    return similarity


def create_thumbnail(
    image_path: str, output_path: str, size: Tuple[int, int] = (200, 200)
) -> str:
    """创建缩略图

    Args:
        image_path: 图像路径
        output_path: 输出路径
        size: 缩略图大小

    Returns:
        输出文件路径
    """
    img = Image.open(image_path)
    img.thumbnail(size, Image.Resampling.LANCZOS)
    img.save(output_path)
    return output_path
