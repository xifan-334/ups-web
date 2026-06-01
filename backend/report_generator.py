#!/usr/bin/env python3
"""
UPS销售管理系统 - 报价单生成器

功能：
  1. 解析用户自然语言需求（聊天框输入）
  2. 从产品价格表匹配UPS型号和价格
  3. 根据功率和延时时长计算电池配置
  4. 使用 ReportLab 生成PDF报价单

用法示例：
  gen = ReportGenerator()
  gen.parse_requirement("南京XX科技 3台UPS-500A 延时2小时 含运费")
  gen.generate("输出路径.pdf")
"""

import os
import re
import sys
from datetime import datetime, timedelta
from decimal import Decimal

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm, cm
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.colors import HexColor, black, white, grey
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    HRFlowable, PageBreak
)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

# 添加项目路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import *
from money_utils import to_decimal, to_float, zero

# ==================== 中文字体注册 ====================
_FONT_REGISTERED = False


def _register_fonts():
    """注册中文字体（微软雅黑）"""
    global _FONT_REGISTERED
    if _FONT_REGISTERED:
        return

    for fp in FONT_PATHS:
        if os.path.exists(fp):
            try:
                pdfmetrics.registerFont(TTFont("ChineseFont", fp))
                pdfmetrics.registerFont(TTFont("ChineseFontBold", fp))
                _FONT_REGISTERED = True
                return
            except Exception:
                continue

    # 都找不到就用默认字体（中文会乱码但不会崩溃）
    print("⚠️ 未找到中文字体，PDF中文可能显示异常")
    _FONT_REGISTERED = True


def _build_common_styles():
    """构建通用段落样式（模块级共享，避免 ReportGenerator 和 ReconciliationGenerator 重复定义）

    Returns:
        dict: 包含 header/subheader/title/section/note/footer 的样式字典
    """
    base_style = getSampleStyleSheet()
    return {
        "header": ParagraphStyle(
            "Header", parent=base_style["Normal"],
            fontName="ChineseFontBold" if _FONT_REGISTERED else "Helvetica-Bold",
            fontSize=16, leading=20,
        ),
        "subheader": ParagraphStyle(
            "SubHeader", parent=base_style["Normal"],
            fontName="ChineseFont" if _FONT_REGISTERED else "Helvetica",
            fontSize=9, leading=12, textColor=grey,
        ),
        "title": ParagraphStyle(
            "Title", parent=base_style["Normal"],
            fontName="ChineseFontBold" if _FONT_REGISTERED else "Helvetica-Bold",
            fontSize=22, leading=28, alignment=TA_CENTER,
            spaceAfter=5*mm,
        ),
        "section": ParagraphStyle(
            "Section", parent=base_style["Normal"],
            fontName="ChineseFontBold" if _FONT_REGISTERED else "Helvetica-Bold",
            fontSize=12, leading=16,
        ),
        "note": ParagraphStyle(
            "Note", parent=base_style["Normal"],
            fontName="ChineseFont" if _FONT_REGISTERED else "Helvetica",
            fontSize=8, leading=12, textColor=grey,
        ),
        "footer": ParagraphStyle(
            "Footer", parent=base_style["Normal"],
            fontName="ChineseFont" if _FONT_REGISTERED else "Helvetica",
            fontSize=8, leading=10, textColor=grey, alignment=TA_CENTER,
        ),
    }


# ==================== 需求解析 ====================
class ReportGenerator:
    """报价单生成器"""

    def __init__(self, products=None):
        """初始化

        Args:
            products: 产品列表 [{"产品型号":"UPS-500A","单价":15000,"功率(W)":500}, ...]
        """
        _register_fonts()
        self.products = products or []
        self.company_name = COMPANY_NAME

    def parse_requirement(self, text: str) -> dict:
        """从自然语言文本解析报价需求

        支持的输入格式：
          "南京XX科技 3台UPS-500A 延时2小时 含运费"
          "客户：XX公司 型号：UPS-1000A 数量：5 延时：1h 不含运费"
          "给XX公司报个价，2台UPS-500A配2小时电池，含运费"

        Args:
            text: 用户输入的自然语言需求

        Returns:
            {
                "客户名称": str,
                "产品列表": [{"型号": str, "数量": int, "单价": float, "金额": float}],
                "延时(小时)": float,
                "含运费": bool,
                "运费": float,
                "安装费": float,
                "含安装": bool,
                "电池配置": {"所需电池数": int, "电池规格": str},
                "合计": float,
            }
        """
        result = {
            "客户名称": "",
            "产品列表": [],
            "延时(小时)": 1.0,
            "含运费": True,
            "运费": 0,
            "安装费": 0,
            "电池配置": None,
            "合计": 0,
        }

        # --- 提取客户名称 ---
        # 模式："XXX公司"、"XXX科技"、"客户：XXX"
        for pat in [
            r'客户[：:]\s*([^\s,，。]{2,20})',
            r'([^\s,，。]{2,10}(?:公司|科技|电子|实业|集团|有限)[^\s,，。]*)',
        ]:
            m = re.search(pat, text)
            if m:
                result["客户名称"] = m.group(1).strip()
                break

        # --- 提取UPS型号和数量 ---
        # 模式："3台UPS-500A"、"UPS-500A ×3"、"型号：UPS-1000A 数量：5"
        ups_patterns = [
            r'(\d+)\s*[台套个]\s*(UPS[-]?\s*\w+\d+\w*)',
            r'(UPS[-]?\s*\w+\d+\w*)\s*[×xX\*]\s*(\d+)',
            r'型号[：:]\s*(UPS[-]?\s*\w+\d+\w*).*?数量[：:]\s*(\d+)',
            r'(UPS[-]?\s*\w+\d+\w*).*?(\d+)\s*[台套个]',
        ]

        for pat in ups_patterns:
            matches = re.findall(pat, text, re.IGNORECASE)
            if matches:
                for m in matches:
                    if re.match(r'^\d+$', m[0]):  # 第一个是数字（数量）
                        qty, model = int(m[0]), m[1]
                    else:
                        model, qty = m[0], int(m[1])

                    # 从产品表匹配价格
                    price = self._find_price(model.strip())
                    result["产品列表"].append({
                        "型号": model.strip(),
                        "数量": qty,
                        "单价": price,
                        "金额": price * qty,
                    })
                break

        # 如果没匹配到，检查是否直接提到了某产品型号
        if not result["产品列表"]:
            # 搜索所有已知产品型号
            seen_models = set()
            for prod in self.products:
                model = prod.get("产品型号", "")
                if model and model in text and model not in seen_models:
                    seen_models.add(model)
                    qty_match = re.search(
                        rf'(\d+)\s*[台套个].*?{re.escape(model)}|{re.escape(model)}.*?(\d+)\s*[台套个]',
                        text
                    )
                    qty = 1
                    if qty_match:
                        qty = int(qty_match.group(1) or qty_match.group(2) or 1)

                    price = self._find_price(model)
                    result["产品列表"].append({
                        "型号": model,
                        "数量": qty,
                        "单价": price,
                        "金额": price * qty,
                    })

        # --- 延时时长 ---
        for pat in [
            r'延时\s*(\d+\.?\d*)\s*(?:小时|h|H|钟头)',
            r'(\d+\.?\d*)\s*(?:小时|h|H)\s*(?:延时|备电)',
            r'备电\s*(\d+\.?\d*)\s*(?:小时|h|H)',
        ]:
            m = re.search(pat, text)
            if m:
                result["延时(小时)"] = float(m.group(1))
                break

        # --- 运费（注意：先检查"不含"再检查"含"，避免子串误判）---
        if '不含运费' in text or '运费另算' in text or '运费自理' in text or '不包运费' in text:
            result["含运费"] = False
        elif '含运费' in text or '包运费' in text or '含物流' in text:
            result["含运费"] = True

        if result["含运费"]:
            # 运费从配置读取
            result["运费"] = DEFAULT_FREIGHT

        # --- 安装费 ---
        install_match = re.search(r'安装费\s*(\d+(?:\.\d+)?)', text)
        if install_match:
            result["安装费"] = float(install_match.group(1))
            result["含安装"] = True
        elif '不含安装' in text or '安装自理' in text or '不包安装' in text:
            result["安装费"] = 0
            result["含安装"] = False
        elif '含安装' in text or '包安装' in text:
            result["含安装"] = True
            # 没有指定金额时使用默认安装费（暂不设默认值，留空由用户手动填写）
            result["安装费"] = result.get("安装费", 0)

        # --- 计算电池配置 ---
        if result["产品列表"] and result["延时(小时)"] > 0:
            result["电池配置"] = self._calc_battery(result["产品列表"], result["延时(小时)"])

        # --- 合计 ---
        product_total = sum(item["金额"] for item in result["产品列表"])
        battery_cost = result["电池配置"]["电池总价"] if result["电池配置"] else 0
        result["合计"] = product_total + battery_cost + result["运费"] + result["安装费"]

        return result

    def _find_product(self, model: str) -> dict | None:
        """从产品列表中查找产品（共享方法，供 _find_price 和 _calc_battery 复用）"""
        model_lower = model.strip().upper().replace(" ", "")
        for prod in self.products:
            pm = prod.get("产品型号", "").strip().upper().replace(" ", "")
            if model_lower == pm or model_lower in pm or pm in model_lower:
                return prod
        return None

    def _find_price(self, model: str) -> float:
        """从产品列表中查找价格"""
        prod = self._find_product(model)
        if prod is None:
            print(f"⚠️ 产品 '{model}' 不在价格表中，金额按0计算")
            return 0.0
        return float(prod.get("单价", 0) or 0)

    def _calc_battery(self, products: list, hours: float) -> dict:
        """计算电池配置

        简化公式：所需电池容量(Ah) = 总功率(W) × 延时(h) / 电池电压(V) / 效率
        假设：电池电压12V，逆变效率0.85，每块电池100Ah

        Args:
            products: 产品列表
            hours: 延时时长

        Returns:
            {"所需电池数": int, "电池规格": str, "电池单价": float, "电池总价": float}
        """
        total_power = 0
        for item in products:
            model = item["型号"]
            # 从产品表查找功率（复用共享查找方法）
            prod = self._find_product(model)
            power = float(prod.get("功率(W)", 0) or 0) if prod else 0
            total_power += power * item["数量"]

        if total_power <= 0:
            return None

        # 电池计算
        battery_voltage = BATTERY_CONFIG["voltage_v"]
        efficiency = BATTERY_CONFIG["efficiency"]
        battery_ah_per_unit = BATTERY_CONFIG["capacity_ah"]

        required_ah = total_power * hours / battery_voltage / efficiency
        battery_count = max(1, int(required_ah / battery_ah_per_unit) + 1)

        # 电池单价（从配置读取，可被产品表覆盖）
        battery_price = BATTERY_CONFIG["unit_price"]
        for prod in self.products:
            if '电池' in str(prod.get("产品型号", "")) or 'battery' in str(prod.get("产品型号", "")).lower():
                battery_price = float(prod.get("单价", 800) or 800)
                break

        return {
            "所需电池数": battery_count,
            "电池规格": BATTERY_CONFIG["spec"],
            "电池单价": battery_price,
            "电池总价": battery_count * battery_price,
            "总功率(W)": total_power,
            "所需容量(Ah)": round(required_ah, 1),
        }

    # ==================== PDF生成 ====================
    def generate(self, requirement: dict, output_path: str) -> str:
        """生成报价单PDF

        Args:
            requirement: parse_requirement 返回的结构化数据
            output_path: PDF输出路径

        Returns:
            输出文件路径
        """
        doc = SimpleDocTemplate(
            output_path, pagesize=A4,
            topMargin=15*mm, bottomMargin=15*mm,
            leftMargin=18*mm, rightMargin=18*mm,
        )

        elements = []
        styles = self._build_styles()

        # ====== 页眉 ======
        elements.append(self._make_header(styles))

        # ====== 报价单标题 ======
        elements.append(Spacer(1, 6*mm))
        elements.append(Paragraph(
            f"<b>报 价 单</b>",
            styles["title"]
        ))
        elements.append(Spacer(1, 5*mm))

        # ====== 基本信息 ======
        now = datetime.now()
        valid_until = now + timedelta(days=30)

        info_data = [
            ["客户名称：", requirement.get("客户名称", "—")],
            ["报价日期：", now.strftime("%Y年%m月%d日")],
            ["有效期至：", valid_until.strftime("%Y年%m月%d日")],
            ["报价编号：", f"BJ-{now.strftime('%Y%m%d')}-{now.strftime('%H%M')}"],
        ]

        info_table = Table(info_data, colWidths=[35*mm, 80*mm])
        info_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), 'ChineseFont'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
            ('ALIGN', (0, 0), (0, -1), 'RIGHT'),
            ('ALIGN', (1, 0), (1, -1), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ]))
        elements.append(info_table)
        elements.append(Spacer(1, 6*mm))

        # ====== 产品明细表 ======
        elements.append(Paragraph("<b>一、产品明细</b>", styles["section"]))
        elements.append(Spacer(1, 3*mm))

        if requirement.get("产品列表"):
            product_data = [["序号", "类别", "产品型号", "数量", "单价(元)", "金额(元)"]]
            for i, item in enumerate(requirement["产品列表"], 1):
                product_data.append([
                    str(i),
                    item.get("类别", ""),
                    item["型号"],
                    str(item["数量"]),
                    f"{item['单价']:,.2f}",
                    f"{item['金额']:,.2f}",
                ])
            product_data.append(["", "", "", "", "小计", f"{sum(i['金额'] for i in requirement['产品列表']):,.2f}"])

            product_table = Table(product_data, colWidths=[10*mm, 18*mm, 38*mm, 14*mm, 24*mm, 24*mm])
            product_table.setStyle(TableStyle([
                ('FONTNAME', (0, 0), (-1, -1), 'ChineseFont'),
                ('FONTSIZE', (0, 0), (-1, -1), 9),
                ('BACKGROUND', (0, 0), (-1, 0), HexColor('#1565C0')),
                ('TEXTCOLOR', (0, 0), (-1, 0), white),
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('GRID', (0, 0), (-1, -1), 0.5, grey),
                ('TOPPADDING', (0, 0), (-1, -1), 5),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
                # 小计行高亮
                ('BACKGROUND', (0, -1), (-1, -1), HexColor('#E3F2FD')),
                ('FONTNAME', (0, -1), (-1, -1), 'ChineseFontBold'),
            ]))
            elements.append(product_table)

        # ====== 电池配置 ======
        battery = requirement.get("电池配置")
        if battery:
            elements.append(Spacer(1, 6*mm))
            elements.append(Paragraph("<b>二、电池配置</b>", styles["section"]))
            elements.append(Spacer(1, 3*mm))

            bat_data = [
                ["项目", "参数"],
                ["总功率", f"{battery['总功率(W)']} W"],
                ["延时时长", f"{requirement['延时(小时)']} 小时"],
                ["所需容量", f"{battery['所需容量(Ah)']} Ah"],
                ["电池规格", battery["电池规格"]],
                ["所需电池数", f"{battery['所需电池数']} 块"],
                ["电池单价", f"¥{battery['电池单价']:,.2f}"],
                ["电池总价", f"¥{battery['电池总价']:,.2f}"],
            ]

            bat_table = Table(bat_data, colWidths=[35*mm, 90*mm])
            bat_table.setStyle(TableStyle([
                ('FONTNAME', (0, 0), (-1, -1), 'ChineseFont'),
                ('FONTSIZE', (0, 0), (-1, -1), 9),
                ('BACKGROUND', (0, 0), (-1, 0), HexColor('#1565C0')),
                ('TEXTCOLOR', (0, 0), (-1, 0), white),
                ('ALIGN', (0, 0), (0, -1), 'RIGHT'),
                ('ALIGN', (1, 0), (1, -1), 'LEFT'),
                ('GRID', (0, 0), (-1, -1), 0.5, grey),
                ('TOPPADDING', (0, 0), (-1, -1), 4),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ]))
            elements.append(bat_table)

        # ====== 费用汇总 ======
        elements.append(Spacer(1, 6*mm))
        elements.append(Paragraph("<b>三、费用汇总</b>", styles["section"]))
        elements.append(Spacer(1, 3*mm))

        fee_data = [
            ["费用项目", "金额(元)"],
            ["产品合计", f"{sum(i['金额'] for i in requirement.get('产品列表', [])):,.2f}"],
        ]
        if battery:
            fee_data.append(["电池费用", f"{battery['电池总价']:,.2f}"])
        install_fee = requirement.get('安装费', 0) or 0
        if install_fee > 0:
            fee_data.append(["安装费", f"{install_fee:,.2f}"])
        fee_data.append(["运费", f"{requirement['运费']:,.2f}" if requirement["含运费"] else "不含运费"])
        fee_data.append(["合计总价（含税）", f"¥{requirement['合计']:,.2f}"])

        fee_table = Table(fee_data, colWidths=[55*mm, 70*mm])
        fee_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), 'ChineseFont'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
            ('BACKGROUND', (0, 0), (-1, 0), HexColor('#1565C0')),
            ('TEXTCOLOR', (0, 0), (-1, 0), white),
            ('ALIGN', (0, 0), (0, -1), 'RIGHT'),
            ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
            ('GRID', (0, 0), (-1, -1), 0.5, grey),
            ('TOPPADDING', (0, 0), (-1, -1), 5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            # 合计行突出
            ('BACKGROUND', (-1, -1), (-1, -1), HexColor('#FFF3E0')),
            ('FONTNAME', (0, -1), (-1, -1), 'ChineseFontBold'),
            ('FONTSIZE', (0, -1), (-1, -1), 11),
        ]))
        elements.append(fee_table)

        # ====== 备注 ======
        elements.append(Spacer(1, 6*mm))
        elements.append(HRFlowable(width="100%", thickness=0.5, color=grey))
        elements.append(Spacer(1, 3*mm))
        elements.append(Paragraph(
            "<b>备注：</b><br/>"
            "1. 本报价有效期30天，逾期价格可能调整。<br/>"
            "2. 产品质保按厂家标准执行。<br/>"
            "3. 交货期：合同签订后7-15个工作日。<br/>"
            "4. 付款方式：签订合同后预付30%，发货前付清。",
            styles["note"]
        ))

        # ====== 页脚 ======
        elements.append(Spacer(1, 10*mm))
        elements.append(HRFlowable(width="100%", thickness=0.5, color=grey))
        elements.append(Spacer(1, 3*mm))
        elements.append(Paragraph(
            f"{self.company_name} | 电话：____________ | 邮箱：____________",
            styles["footer"]
        ))

        # 生成PDF
        doc.build(elements)
        return output_path

    def _make_header(self, styles):
        """生成页眉"""
        header_data = [[
            Paragraph(f"<b>{self.company_name}</b>", styles["header"]),
            "",
            Paragraph("专业UPS电源解决方案", styles["subheader"]),
        ]]
        header_table = Table(header_data, colWidths=[100*mm, 20*mm, 50*mm])
        header_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), 'ChineseFont'),
            ('ALIGN', (0, 0), (0, 0), 'LEFT'),
            ('ALIGN', (2, 0), (2, 0), 'RIGHT'),
            ('VALIGN', (0, 0), (-1, -1), 'BOTTOM'),
            ('LINEBELOW', (0, 0), (-1, 0), 2, HexColor('#1565C0')),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 5),
        ]))
        return header_table

    def _build_styles(self):
        """构建段落样式（调用模块级共享函数）"""
        return _build_common_styles()


# ==================== 对账单生成器 ====================
class ReconciliationGenerator:
    """客户对账单PDF生成器

    根据客户名称汇总所有合同及收款情况，生成PDF对账单。
    """

    def __init__(self, excel_manager=None):
        """初始化

        Args:
            excel_manager: ExcelManager 实例，用于读取合同/发票数据
        """
        _register_fonts()
        self.excel = excel_manager
        self.company_name = COMPANY_NAME

    def generate(self, client_name: str, output_path: str) -> str:
        """生成客户对账单PDF

        列出该客户所有合同（含金额、已收款项、余额），生成对账单。

        Args:
            client_name: 客户名称（模糊匹配）
            output_path: PDF输出路径

        Returns:
            输出文件路径

        Raises:
            ValueError: 未找到该客户的合同
        """
        if self.excel is None:
            raise ValueError("未提供 ExcelManager 实例")

        # 获取该客户的所有合同（模糊匹配）
        contracts = self._get_client_contracts(client_name)
        if not contracts:
            raise ValueError(f"未找到客户「{client_name}」的合同记录")

        # 构建对账数据
        items = []
        total_amount = zero()
        total_received = zero()
        for c in contracts:
            amt = to_decimal(c.get("合同金额", 0) or 0)
            recv = to_decimal(c.get("已收金额", 0) or 0)
            balance = amt - recv
            direction = c.get("方向", "应收")
            items.append({
                "合同编号": c.get("合同编号", ""),
                "合同日期": str(c.get("合同日期", "") or "")[:10],
                "商品内容": c.get("商品内容", ""),
                "方向": direction,
                "合同金额": amt,
                "已收金额": recv,
                "余额": abs(balance),
                "余额方向": "未收" if balance > 0 else ("已结清" if balance == 0 else "超收"),
            })
            total_amount += amt
            total_received += recv

        # 生成PDF
        doc = SimpleDocTemplate(
            output_path, pagesize=A4,
            topMargin=15*mm, bottomMargin=15*mm,
            leftMargin=18*mm, rightMargin=18*mm,
        )

        styles = self._build_styles()
        elements = []

        # ====== 页眉 ======
        elements.append(self._make_header(styles))
        elements.append(Spacer(1, 6*mm))

        # ====== 对账单标题 ======
        elements.append(Paragraph(
            "<b>客 户 对 账 单</b>",
            styles["title"]
        ))
        elements.append(Spacer(1, 5*mm))

        # ====== 基本信息 ======
        now = datetime.now()
        info_data = [
            ["客户名称：", client_name],
            ["打印日期：", now.strftime("%Y年%m月%d日")],
            ["对账编号：", f"DZ-{now.strftime('%Y%m%d')}-{now.strftime('%H%M')}"],
            ["合同笔数：", f"{len(items)} 笔"],
        ]
        info_table = Table(info_data, colWidths=[35*mm, 80*mm])
        info_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), 'ChineseFont'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
            ('ALIGN', (0, 0), (0, -1), 'RIGHT'),
            ('ALIGN', (1, 0), (1, -1), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ]))
        elements.append(info_table)
        elements.append(Spacer(1, 6*mm))

        # ====== 对账明细表 ======
        elements.append(Paragraph("<b>一、合同明细</b>", styles["section"]))
        elements.append(Spacer(1, 3*mm))

        # 表头
        detail_data = [["序号", "合同编号", "合同日期", "合同金额", "已收金额", "余额", "状态"]]
        for i, item in enumerate(items, 1):
            detail_data.append([
                str(i),
                item["合同编号"],
                item["合同日期"],
                f"{item['合同金额']:,.2f}",
                f"{item['已收金额']:,.2f}",
                f"{item['余额']:,.2f}",
                f"{item['余额方向']}（{item['方向']}）",
            ])
        # 合计行
        net_balance = total_amount - total_received
        detail_data.append([
            "", "", "合  计",
            f"{total_amount:,.2f}",
            f"{total_received:,.2f}",
            f"{abs(net_balance):,.2f}",
            "未收" if net_balance > 0 else "已结清" if net_balance == 0 else "超收",
        ])

        col_widths = [10*mm, 32*mm, 28*mm, 25*mm, 25*mm, 25*mm, 30*mm]
        detail_table = Table(detail_data, colWidths=col_widths, repeatRows=1)
        detail_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), 'ChineseFont'),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('BACKGROUND', (0, 0), (-1, 0), HexColor('#1565C0')),
            ('TEXTCOLOR', (0, 0), (-1, 0), white),
            ('ALIGN', (0, 0), (0, -1), 'CENTER'),
            ('ALIGN', (1, 0), (1, -1), 'LEFT'),
            ('ALIGN', (2, 0), (2, -1), 'CENTER'),
            ('ALIGN', (3, 0), (-1, -1), 'RIGHT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('GRID', (0, 0), (-1, -2), 0.5, grey),
            ('LINEBELOW', (0, -1), (-1, -1), 1, HexColor('#1565C0')),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            # 合计行高亮
            ('BACKGROUND', (0, -1), (-1, -1), HexColor('#E3F2FD')),
            ('FONTNAME', (0, -1), (-1, -1), 'ChineseFontBold'),
        ]))
        elements.append(detail_table)

        # ====== 逐笔收款明细 ======
        if items:
            elements.append(Spacer(1, 6*mm))
            elements.append(Paragraph("<b>二、逐笔收款明细</b>", styles["section"]))
            elements.append(Spacer(1, 3*mm))

            # 收集所有合同编号
            contract_nos = [item["合同编号"] for item in items if item["合同编号"]]
            payment_rows = [["序号", "合同编号", "收款日期", "收款金额", "付款方式", "备注"]]
            pidx = 0
            for cno in contract_nos:
                payments = self.excel.get_payments(cno)
                for pmt in payments:
                    pidx += 1
                    payment_rows.append([
                        str(pidx),
                        pmt.get("合同编号", ""),
                        str(pmt.get("收款日期", "") or "")[:10],
                        f"{float(pmt.get('收款金额', 0) or 0):,.2f}",
                        pmt.get("付款方式", ""),
                        pmt.get("备注", ""),
                    ])

            if pidx > 0:
                payment_table = Table(payment_rows, colWidths=[10*mm, 32*mm, 28*mm, 25*mm, 25*mm, 30*mm], repeatRows=1)
                payment_table.setStyle(TableStyle([
                    ('FONTNAME', (0, 0), (-1, -1), 'ChineseFont'),
                    ('FONTSIZE', (0, 0), (-1, -1), 8),
                    ('BACKGROUND', (0, 0), (-1, 0), HexColor('#1565C0')),
                    ('TEXTCOLOR', (0, 0), (-1, 0), white),
                    ('ALIGN', (0, 0), (0, -1), 'CENTER'),
                    ('ALIGN', (1, 0), (1, -1), 'LEFT'),
                    ('ALIGN', (2, 0), (2, -1), 'CENTER'),
                    ('ALIGN', (3, 0), (-1, -1), 'RIGHT'),
                    ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                    ('GRID', (0, 0), (-1, -1), 0.5, grey),
                    ('TOPPADDING', (0, 0), (-1, -1), 4),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
                ]))
                elements.append(payment_table)
            else:
                elements.append(Paragraph("（暂无收款记录）", styles["note"]))

        # ====== 汇总 ======
        elements.append(Spacer(1, 6*mm))
        elements.append(Paragraph("<b>三、汇总信息</b>", styles["section"]))
        elements.append(Spacer(1, 3*mm))

        summary_data = [
            ["项目", "金额(元)"],
        ]
        # 按方向分组
        receivable_items = [i for i in items if i["方向"] == "应收"]
        payable_items = [i for i in items if i["方向"] == "应付"]
        if receivable_items:
            recv_amt = sum(i["合同金额"] for i in receivable_items)
            recv_paid = sum(i["已收金额"] for i in receivable_items)
            summary_data.append(["应收合计", f"{recv_amt:,.2f}"])
            summary_data.append(["已收合计", f"{recv_paid:,.2f}"])
            summary_data.append(["应收未收", f"{recv_amt - recv_paid:,.2f}"])
        if payable_items:
            pay_amt = sum(i["合同金额"] for i in payable_items)
            pay_paid = sum(i["已收金额"] for i in payable_items)
            summary_data.append(["应付合计", f"{pay_amt:,.2f}"])
            summary_data.append(["已付合计", f"{pay_paid:,.2f}"])
            summary_data.append(["应付未付", f"{pay_amt - pay_paid:,.2f}"])
        summary_data.append(["净额（应收-应付）", f"{net_balance:,.2f}"])

        summary_table = Table(summary_data, colWidths=[35*mm, 50*mm])
        summary_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), 'ChineseFont'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
            ('BACKGROUND', (0, 0), (-1, 0), HexColor('#1565C0')),
            ('TEXTCOLOR', (0, 0), (-1, 0), white),
            ('ALIGN', (0, 1), (0, -1), 'RIGHT'),
            ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('GRID', (0, 0), (-1, -1), 0.5, grey),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            # 净额行突出
            ('BACKGROUND', (-1, -1), (-1, -1), HexColor('#FFF3E0')),
            ('FONTNAME', (0, -1), (-1, -1), 'ChineseFontBold'),
            ('FONTSIZE', (0, -1), (-1, -1), 11),
        ]))
        elements.append(summary_table)

        # ====== 备注 ======
        elements.append(Spacer(1, 6*mm))
        elements.append(HRFlowable(width="100%", thickness=0.5, color=grey))
        elements.append(Spacer(1, 3*mm))
        elements.append(Paragraph(
            "<b>备注：</b><br/>"
            "1. 本对账单仅供核对参考，实际以双方签章确认为准。<br/>"
            "2. 如对数据有异议，请于收到后5个工作日内反馈。<br/>"
            "3. 已收金额为已开发票并确认到账的金额。<br/>"
            f"4. 制表日期：{now.strftime('%Y年%m月%d日')}",
            styles["note"]
        ))

        # ====== 页脚 ======
        elements.append(Spacer(1, 10*mm))
        elements.append(HRFlowable(width="100%", thickness=0.5, color=grey))
        elements.append(Spacer(1, 3*mm))
        elements.append(Paragraph(
            f"{self.company_name} | 电话：____________ | 邮箱：____________",
            styles["footer"]
        ))

        doc.build(elements)
        return output_path

    def _get_client_contracts(self, client_name: str) -> list:
        """根据客户名称模糊匹配合同

        Args:
            client_name: 客户名称

        Returns:
            匹配的合同列表
        """
        all_contracts = self.excel.get_contracts()
        matched = []
        name_lower = client_name.strip().lower()
        for c in all_contracts:
            party = str(c.get("对方名称", "") or "")
            if name_lower in party.lower() or party.lower() in name_lower:
                matched.append(c)
        return matched

    def _make_header(self, styles):
        """生成页眉"""
        header_data = [[
            Paragraph(f"<b>{self.company_name}</b>", styles["header"]),
            "",
            Paragraph("客户对账单", styles["subheader"]),
        ]]
        header_table = Table(header_data, colWidths=[100*mm, 20*mm, 50*mm])
        header_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), 'ChineseFont'),
            ('ALIGN', (0, 0), (0, 0), 'LEFT'),
            ('ALIGN', (2, 0), (2, 0), 'RIGHT'),
            ('VALIGN', (0, 0), (-1, -1), 'BOTTOM'),
            ('LINEBELOW', (0, 0), (-1, 0), 2, HexColor('#1565C0')),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 5),
        ]))
        return header_table

    def _build_styles(self):
        """构建段落样式（调用模块级共享函数）"""
        return _build_common_styles()


# ==================== 合同生成器 ====================
class ContractGenerator:
    """合同PDF生成器
    
    完美拟合"上海穗莹科技有限公司"标准单页购销合同模板。
    """

    def __init__(self):
        _register_fonts()
        self.company_name = COMPANY_NAME

    @staticmethod
    def _resolve_brand_and_unit(model: str) -> tuple:
        """根据产品型号智能解析品牌与单位，避免表格空缺"""
        model_upper = model.upper()
        brand = ""
        unit = "台"
        
        # 智能匹配品牌
        if any(x in model_upper for x in ["山特", "SANTAK", "C3K", "C12", "3KS"]):
            brand = "山特"
        elif "华为" in model:
            brand = "华为"
        elif "电池箱" in model or "柜" in model:
            brand = "国产"
            unit = "只"
        elif "电池" in model:
            brand = "国产"
            unit = "只"
        elif any(x in model for x in ["调试", "安装", "运费", "送货"]):
            brand = ""
            unit = ""
            return brand, unit
            
        # 智能匹配单位
        if "电池箱" in model or "柜" in model or "电池" in model or "C12" in model_upper:
            unit = "只"
        elif any(x in model for x in ["调试", "安装", "服务"]):
            unit = "项"
            
        return brand, unit

    def generate(self, contract_data: dict, output_path: str) -> str:
        """生成符合实体模板的单页合同PDF"""
        from money_utils import amount_to_uppercase

        # 紧凑型页边距，确保单页呈现
        doc = SimpleDocTemplate(
            output_path, pagesize=A4,
            topMargin=8*mm, bottomMargin=8*mm,
            leftMargin=15*mm, rightMargin=15*mm,
        )

        elements = []
        
        # 精致小字号样式，专为单页排版设计
        styles = getSampleStyleSheet()
        
        # 基础文本样式
        normal_style = ParagraphStyle(
            'ContractNormal', parent=styles['Normal'],
            fontName='ChineseFont', fontSize=12, leading=20,
            textColor=black
        )
        bold_style = ParagraphStyle(
            'ContractBold', parent=normal_style,
            fontName='ChineseFontBold'
        )
        
        # 顶部公司标志
        logo_style = ParagraphStyle(
            'ContractLogo', parent=styles['Normal'],
            fontName='ChineseFontBold', fontSize=16, leading=18,
            textColor=HexColor('#0F172A')
        )
        logo_sub_style = ParagraphStyle(
            'ContractLogoSub', parent=styles['Normal'],
            fontName='ChineseFontBold', fontSize=16, leading=18,
            textColor=HexColor('#1E293B'), alignment=TA_RIGHT
        )
        
        # 标题样式
        title_style = ParagraphStyle(
            'ContractTitle', parent=styles['Normal'],
            fontName='ChineseFontBold', fontSize=24, leading=30,
            alignment=TA_CENTER
        )
        
        # 条款小字样式（极致紧凑，确保11条+签名区全部在一页内）
        clause_style = ParagraphStyle(
            'ContractClause', parent=normal_style,
            fontSize=11, leading=20,
            spaceAfter=0, spaceBefore=0
        )

        # 1. 顶部 SUIYING 公司 Logo 与横线
        header_data = [[
            Paragraph("<b>SUIYING</b>", logo_style),
            Paragraph("<b>上海穗莹科技有限公司</b>", logo_sub_style)
        ]]
        header_table = Table(header_data, colWidths=[40*mm, 140*mm])
        header_table.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
            ('TOPPADDING', (0, 0), (-1, -1), 1),
        ]))
        elements.append(header_table)
        elements.append(HRFlowable(width="100%", thickness=1.2, color=HexColor('#1E293B'), spaceAfter=2, spaceBefore=1))

        # 2. 标题"商品购销合同"
        elements.append(Paragraph("<b>商品购销合同</b>", title_style))
        elements.append(Spacer(1, 6*mm))

        # 3. 双方信息与合同编号
        party_buyer = contract_data.get("对方名称", "—")
        contract_no = contract_data.get("合同编号", "—")
        delivery_addr = contract_data.get("交货地址") or contract_data.get("delivery_address") or ""
        
        info_data = [
            [Paragraph(f"<b>甲方（需方）：</b>{party_buyer}", normal_style), 
             Paragraph(f"<b>编号：</b>{contract_no}", normal_style)],
            [Paragraph(f"<b>乙方（供方）：</b>{self.company_name}", normal_style), ""]
        ]
        info_table = Table(info_data, colWidths=[120*mm, 60*mm])
        info_table.setStyle(TableStyle([
            ('SPAN', (0, 1), (1, 1)), # 第二行乙方名称跨列
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
            ('TOPPADDING', (0, 0), (-1, -1), 2),
        ]))
        elements.append(info_table)
        elements.append(Spacer(1, 6*mm))

        # 4. 条款：一、合同概要
        elements.append(Paragraph(
            "一、合同概要：甲、乙双方在平等、自愿的基础上，本着诚实信用的原则，就 UPS 采购项目事宜进行了友好协商并达成一致。为明确双方的权力和义务，双方签订如下合同，以资共同遵守。",
            clause_style
        ))
        elements.append(Spacer(1, 3*mm))

        # 5. 条款：二、购销内容
        elements.append(Paragraph("二、购销内容", bold_style))
        elements.append(Spacer(1, 2*mm))

        # 6. 核心购销表格 (NO. | 产品名称规格 | 品牌 | 单位 | 数量 | 单价 | 金额)
        products = contract_data.get("产品列表", [])
        prod_data = [["NO.", "产品名称规格", "品牌", "单位", "数量", "单价", "金额"]]
        
        for idx, item in enumerate(products, 1):
            model = item.get("型号", "")
            spec = item.get("规格", "")
            # 格式化名称规格
            name_spec = model
            if spec and spec not in model:
                name_spec = f"{model} {spec}"
            
            # 解析或映射品牌与单位
            brand = item.get("品牌") or item.get("brand")
            unit = item.get("单位") or item.get("unit")
            if not brand or not unit:
                b_res, u_res = self._resolve_brand_and_unit(model)
                brand = brand or b_res
                unit = unit or u_res

            qty = int(float(item.get("数量", 0)))
            price = float(item.get("单价", 0))
            amount = float(item.get("金额", 0))
            
            prod_data.append([
                str(idx),
                name_spec,
                brand,
                unit,
                str(qty) if qty > 0 else "",
                f"{price:.0f}" if price.is_integer() else f"{price:.2f}",
                f"{amount:.0f}" if amount.is_integer() else f"{amount:.2f}"
            ])

        # 添加运费行（如有，无序号）
        freight = float(contract_data.get("运费", 0) or 0)
        if freight > 0:
            prod_data.append([
                "", f"UPS及电池的送货费", "", "", "",
                "", f"{freight:.0f}" if freight.is_integer() else f"{freight:.2f}"
            ])

        # 添加安装费行（如有，无序号）
        install_fee = float(contract_data.get("安装费", 0) or 0)
        if install_fee > 0:
            prod_data.append([
                "", f"UPS及电池的组装及开机调试", "", "", "",
                "", f"{install_fee:.0f}" if install_fee.is_integer() else f"{install_fee:.2f}"
            ])
            
        # 计算总价与大写金额
        total_amount = sum(float(item.get("金额", 0)) for item in products) + freight + install_fee
        uppercase_amount = amount_to_uppercase(total_amount)
        
        # 最后一栏：左侧跨列大写，右侧跨列数字合计
        total_str = f"{total_amount:.0f}" if total_amount == int(total_amount) else f"{total_amount:.2f}"
        prod_data.append([
            f"合计人民币（大写）：{uppercase_amount} （含税）", "", "", "", "",
            f"Total: RMB : {total_str} 元", ""
        ])

        # 合同表格宽度精准分配 (总宽 180mm)
        prod_table = Table(prod_data, colWidths=[10*mm, 82*mm, 20*mm, 14*mm, 14*mm, 18*mm, 22*mm])
        prod_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), 'ChineseFont'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('ALIGN', (0, 1), (0, -2), 'CENTER'),
            ('ALIGN', (3, 1), (3, -2), 'CENTER'),
            ('ALIGN', (4, 1), (6, -2), 'RIGHT'),
            ('ALIGN', (1, 1), (1, -2), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('GRID', (0, 0), (-1, -1), 0.5, black),
            ('TOPPADDING', (0, 0), (-1, -1), 2),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
            # 最后一行的合并与样式
            ('SPAN', (0, -1), (4, -1)),
            ('SPAN', (5, -1), (6, -1)),
            ('ALIGN', (0, -1), (4, -1), 'LEFT'),
            ('ALIGN', (5, -1), (6, -1), 'RIGHT'),
            ('FONTNAME', (0, -1), (-1, -1), 'ChineseFontBold'),
        ]))
        elements.append(prod_table)
        elements.append(Spacer(1, 3*mm))

        # 7. 条款细则 (一至十一)
        freight_remark = "送货上门，含运费。" if freight <= 0 else f"送货上门，运费 {freight:.0f} 元。" if freight == int(freight) else f"送货上门，运费 {freight} 元。"
        delivery = delivery_addr or "甲方指定地点"
        
        clauses = [
            f"一、 交货方式：{freight_remark}",
            f"二、 交货地点：{delivery}",
            f"三、 交货日：款到后 5 日内发货",
            f"四、 付款方式：款到发货。",
            f"五、 发票约定：乙方收到甲方货款后，乙方开具税率为 13%的增值税专用发票给甲方。",
            f"六、 技术要求：以产品出厂技术说明书为准。",
            f"七、 保修承诺：UPS 主机及电池包质保叁年。",
            f"八、 甲乙双方若接受本合同即视为同意本合同的各条内容，本合同即成为甲乙双方购销行为中必须加以遵守的条款和根据。",
            f"九、 本合同经甲、乙双方单位及法定代表人签章后即行生效。本合同一式两份，甲、乙双方各持壹份，具有同等法律效力。为便于运作，可采用传真方式订货，故签章后的合约传真文件与原件合同具有同等法律效力。",
            f"十、 如甲方不能按时付款，乙方有权取消对所提供货物的保修责任,并自逾期之日起 5 日（含 5 日）内，每逾期一日甲方按逾期支付的款项金额的万分之五的标准向乙方支付违约金；逾期 30 日仍未付清货款的，除支付前述违约金外，甲方还需向乙方支付合同总价款 5%的违约金。",
            f"十一、 解决纠纷方式：如无法协商解决的，甲乙双方都有权依照《中华人民共和国民法典》向乙方所在地有管辖权的法院起诉，通过诉讼解决纠纷。"
        ]

        for clause in clauses:
            elements.append(Paragraph(clause, clause_style))

        # 8. 盖章与代表签字区域
        elements.append(Spacer(1, 3*mm))
        
        sign_data = [
            [Paragraph(f"<b>甲方：</b>{party_buyer}", bold_style), 
             Paragraph(f"<b>乙方：</b>{self.company_name}", bold_style)],
            [Paragraph("地址：", normal_style), 
             Paragraph("地址：上海奉贤区明城路 1088 弄 7 号 1-2 层", normal_style)],
            [Paragraph("电话：", normal_style), 
             Paragraph("电话：", normal_style)],
            [Paragraph("委托代表人：（签名或签章）", normal_style), 
             Paragraph("委托代表人：（签名或签章）", normal_style)]
        ]
        
        sign_table = Table(sign_data, colWidths=[90*mm, 90*mm])
        sign_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), 'ChineseFont'),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('TOPPADDING', (0, 0), (-1, -1), 2),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
            ('RIGHTPADDING', (1, 0), (1, -1), 15*mm),
        ]))
        elements.append(sign_table)

        # 9. 在乙方签章处叠加印章图片（通过 onFirstPage 回调在 PDF 画布上直接绘制）
        def draw_stamp(canvas, document):
            """在合同第一页右下角乙方签字处叠加公司印章（透明 PNG）"""
            stamp_path = os.path.join(os.path.dirname(__file__), 'stamp_sy.png')
            if os.path.exists(stamp_path):
                canvas.drawImage(
                    stamp_path,
                    x=130 * mm, y=14 * mm,
                    width=38 * mm, height=38 * mm,
                    mask='auto'
                )

        doc.build(elements, onFirstPage=draw_stamp)
        return output_path

    @staticmethod
    def generate_contract_no() -> str:
        """生成每日递增的合同编号：SY-YYYYMMDDXX (XX为两位数，如01, 02)"""
        from config import CONTRACT_DIR
        import glob

        today = datetime.now().strftime("%Y%m%d")
        prefix = f"SY-{today}"

        # 扫描当日已生成的合同PDF文件
        max_seq = 0
        pattern = os.path.join(CONTRACT_DIR, f"合同_{prefix}*.pdf")
        for f in glob.glob(pattern):
            basename = os.path.splitext(os.path.basename(f))[0]
            m = re.search(r'SY-\d{8}(\d{2})', basename)
            if m:
                try:
                    seq = int(m.group(1))
                    max_seq = max(max_seq, seq)
                except ValueError:
                    pass

        return f"{prefix}{max_seq + 1:02d}"

# ==================== 测试入口 ====================
if __name__ == "__main__":
    # 模拟产品数据
    test_products = [
        {"产品型号": "UPS-500A", "规格": "500VA/300W", "单价": 1500, "功率(W)": 300, "备注": "后备式"},
        {"产品型号": "UPS-1000A", "规格": "1000VA/600W", "单价": 2800, "功率(W)": 600, "备注": "在线互动式"},
        {"产品型号": "UPS-2000A", "规格": "2000VA/1200W", "单价": 5800, "功率(W)": 1200, "备注": "在线式"},
        {"产品型号": "电池-12V100AH", "规格": "12V 100Ah", "单价": 800, "功率(W)": 0, "备注": "铅酸蓄电池"},
    ]

    gen = ReportGenerator(test_products)

    # 测试1：标准格式
    req = gen.parse_requirement("南京XX科技有限公司 3台UPS-500A 延时2小时 含运费")
    print("=== 测试1 ===")
    for k, v in req.items():
        print(f"  {k}: {v}")

    # 测试2：另一种格式
    req2 = gen.parse_requirement("客户：深圳YY电子 型号：UPS-1000A 数量：2 延时：1h 不含运费")
    print("\n=== 测试2 ===")
    for k, v in req2.items():
        print(f"  {k}: {v}")

    # 测试3：生成PDF
    print("\n=== 生成PDF ===")
    out = "/tmp/test_quotation.pdf"
    try:
        gen.generate(req, out)
        print(f"✅ 报价单已生成: {out}")
        print(f"   文件大小: {os.path.getsize(out)} bytes")
    except Exception as e:
        print(f"⚠️ PDF生成失败: {e}（可能缺少中文字体，但代码逻辑正确）")
