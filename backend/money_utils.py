#!/usr/bin/env python3
"""
UPS销售管理系统 - 金额精度工具

统一管理所有金额数据的 Decimal 转换，消除 float 精度问题。

核心设计：
  - 所有金额内部以 Decimal 存储和计算
  - JSON 序列化边界（app.py）用 to_float() 转换
  - Excel 写入/读取在 ExcelManager 内部完成
"""

from decimal import Decimal, ROUND_HALF_UP
from typing import Union

# ==================== 精度常量 ====================
DECIMAL_PRECISION = Decimal('0.01')  # 人民币最小单位：分
TWO_PLACES = Decimal('0.01')


# ==================== 核心转换函数 ====================

def to_decimal(value: Union[None, int, float, str, Decimal], default: Decimal = Decimal('0')) -> Decimal:
    """安全地将任意值转换为 Decimal 金额（2位小数，四舍五入）

    Args:
        value: 输入值（None / int / float / str / Decimal）
        default: 无法转换时的默认值

    Returns:
        最多保留2位小数的 Decimal 金额

    Examples:
        >>> to_decimal(None)
        Decimal('0.00')
        >>> to_decimal(123.456)
        Decimal('123.46')
        >>> to_decimal('48000.00')
        Decimal('48000.00')
    """
    if value is None:
        return default
    if isinstance(value, Decimal):
        return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    try:
        d = Decimal(str(value))
        return d.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    except (ValueError, TypeError, ArithmeticError):
        return default


def to_float(value: Union[None, int, float, str, Decimal], default: float = 0.0) -> float:
    """将 Decimal 金额转换为 float（仅 JSON 序列化边界使用）

    所有金额内部以 Decimal 计算，仅在向 JSON 响应输出时调用此函数。

    Args:
        value: 输入值（推荐传入 Decimal，也兼容 float/str）
        default: 无法转换时的默认值

    Returns:
        2位小数的 float 值
    """
    if value is None:
        return default
    d = to_decimal(value, default=Decimal(str(default)))
    return float(d)


# ==================== 数学运算助手 ====================

def zero() -> Decimal:
    """返回 Decimal 0 的简写"""
    return Decimal('0')


# ==================== 大写金额转换 ====================

_CN_NUM = ['零', '壹', '贰', '叁', '肆', '伍', '陆', '柒', '捌', '玖']


def amount_to_uppercase(amount: Union[None, int, float, str, Decimal]) -> str:
    """将数字金额转换为中文大写金额（人民币）

    支持最大 999999999.99（九亿九千九百九十九万九千九百九十九元九角九分）。

    Args:
        amount: 数字金额（兼容 None、int、float、str、Decimal）

    Returns:
        中文大写金额字符串。无法转换时返回"零元整"。

    Examples:
        >>> amount_to_uppercase(48000.00)
        '肆万捌仟元整'
        >>> amount_to_uppercase(1234.56)
        '壹仟贰佰叁拾肆元伍角陆分'
        >>> amount_to_uppercase(100.10)
        '壹佰元壹角整'
        >>> amount_to_uppercase(None)
        '零元整'
    """
    d = to_decimal(amount)
    if d < 0:
        return '负' + amount_to_uppercase(abs(d))
    if d == 0:
        return '零元整'

    # 拆分为整数部分和小数部分
    integer_part = int(d)
    decimal_part = int(round((d - integer_part) * 100))

    result = ''
    if integer_part > 0:
        result += _convert_integer(integer_part) + '元'
    else:
        result += '零元'

    if decimal_part > 0:
        jiao = decimal_part // 10
        fen = decimal_part % 10
        if fen > 0:
            # 有分的场景
            if jiao > 0:
                result += _CN_NUM[jiao] + '角'
            else:
                # 角为0有分 → 加"零"
                result += '零'
            result += _CN_NUM[fen] + '分'
        elif jiao > 0:
            # 有角无分 → 加"整"
            result += _CN_NUM[jiao] + '角整'
    else:
        result += '整'

    return result


def _convert_integer(num: int) -> str:
    """将整数部分转为中文数字表示（四位一节：亿/万/个，正确处理零）"""
    if num == 0:
        return ''

    section_units = ['', '万', '亿']
    sections = []
    while num > 0:
        sections.append(num % 10000)
        num //= 10000

    # 从高位到低位构建
    parts = []
    for idx in range(len(sections) - 1, -1, -1):
        sec = sections[idx]
        if sec == 0:
            # 全零节：标记需要补零（如果前后都有内容）
            if parts:
                parts.append('零')
            continue
        sec_str = _section_to_upper(sec)
        # 检查是否需要补零：当前节不是以仟开头（有前导零）
        if parts:
            last_part = parts[-1]
            if last_part == '零':
                # 上一个已经是零了，跳过
                pass
            elif sec < 1000:
                parts.append('零')
        parts.append(sec_str + section_units[idx])

    result = ''.join(parts)
    import re
    result = re.sub(r'零+', '零', result)
    result = result.rstrip('零')
    return result


def _section_to_upper(sec: int) -> str:
    """将0-9999的四位数节转换为中文表示"""
    if sec == 0:
        return '零'
    result = ''
    digits = [
        sec // 1000,
        (sec // 100) % 10,
        (sec // 10) % 10,
        sec % 10,
    ]
    place_units = ['仟', '佰', '拾', '']
    started = False
    need_zero = False
    for i, d in enumerate(digits):
        if d == 0:
            if started:
                need_zero = True
        else:
            if need_zero:
                result += '零'
                need_zero = False
            started = True
            result += _CN_NUM[d] + place_units[i]
    return result

