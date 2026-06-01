#!/usr/bin/env python3
"""UPS销售管理系统 - PDF解析引擎
使用 PyMuPDF 提取PDF文本，正则提取合同/发票关键字段

支持：
  - 自动识别文档类型（合同 / 发票）
  - 合同解析：需方、供方、金额、日期、内容
  - 发票解析：发票号码、日期、金额、购销方
  - 角色判断：我司是销售方还是购买方
"""

import re
import os
import fitz  # PyMuPDF
from decimal import Decimal
from money_utils import to_decimal


# ==================== 文本预处理 ====================
def _is_short_line(s: str) -> bool:
    """判断一行是否为需要合并的短行（单字或极短片段）

    电子发票PDF可能将「购买方信息」拆成逐行单字：
        购
        买
        方
        信
        息
    本函数识别此类需要合并的短行。

    Args:
        s: 单行文本（已 strip）

    Returns:
        True 表示此行应参与短行合并
    """
    if not s:
        return False
    # 纯数字/编码行不合并
    if re.match(r'^[\d\s,.A-Za-z/\-]+$', s):
        return False
    # 常见独立关键词不合并
    standalone = {'NO', 'No', 'NO.', 'No.', 'RMB', 'Total', '合计', '小计', '备注', '单位'}
    if s in standalone:
        return False
    # 长度 <= 3 且包含中文字符 → 候选短行
    if len(s) <= 3 and bool(re.search(r'[\u4e00-\u9fff]', s)):
        return True
    # 纯中文标点（：、等）也合并
    if len(s) <= 2 and bool(re.match(r'^[\u3000-\u303f\uff00-\uffef\u2010-\u2030\u2212]+$', s)):
        return True
    return False


def _merge_short_lines(text: str) -> str:
    """合并PDF文本中被拆成单字的连续短行

    电子发票PDF有时会将「购买方信息」拆成独立单字行：
        购
        买
        方
        信
        息
    合并后文本中变为「购买方信息」，后续正则即可正常匹配。

    Args:
        text: 原始PDF提取文本

    Returns:
        短行合并后的文本（非短行行结构不变）
    """
    lines = text.split('\n')
    merged = []
    i = 0
    while i < len(lines):
        stripped = lines[i].strip()
        if _is_short_line(stripped):
            # 开始收集连续短行
            buf = [stripped]
            j = i + 1
            while j < len(lines):
                next_s = lines[j].strip()
                if _is_short_line(next_s):
                    buf.append(next_s)
                    j += 1
                else:
                    break
            if len(buf) >= 2:
                # 合并成一行
                merged.append(''.join(buf))
                i = j
                continue
        # 非短行或单条短行不合并
        merged.append(lines[i])
        i += 1
    return '\n'.join(merged)


# ==================== 文本提取 ====================
def extract_pdf_text(pdf_path: str, ocr_fallback: bool = False) -> tuple:
    """从PDF文件中提取全部文本

    Args:
        pdf_path: PDF文件路径
        ocr_fallback: 如果为True，当PyMuPDF提取不到文本时自动
                      使用PaddleOCR进行OCR识别（扫描件兜底）

    Returns:
        (text: str, ocr_used: bool)
        text: 提取的文本内容（UTF-8）
        ocr_used: 是否使用了OCR兜底

    Raises:
        FileNotFoundError: 文件不存在
        ValueError: PDF损坏或无法读取，且OCR兜底也失败/不可用时
        ImportError: OCR兜底所需的PaddleOCR依赖未安装
    """
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"PDF文件不存在: {pdf_path}")
    try:
        doc = fitz.open(pdf_path)
    except Exception as e:
        raise ValueError(f"无法打开PDF文件（可能已损坏或加密）: {e}")
    try:
        texts = []
        for page in doc:
            try:
                t = page.get_text()
                if t:
                    texts.append(t)
            except Exception:
                pass  # 单页提取失败不阻塞整体
        result = "\n".join(texts)
        if result.strip():
            return result, False  # PyMuPDF提取成功，未使用OCR
        # PyMuPDF提取不到文本 → OCR兜底
        if not ocr_fallback:
            raise ValueError("PDF未提取到文本（可能为扫描件，需要OCR）")
        try:
            from ocr_engine import ocr_pdf
            ocr_text = ocr_pdf(pdf_path)
            return ocr_text, True
        except ImportError as e:
            raise ImportError(
                "PDF为扫描件，但PaddleOCR未安装。\n"
                "请执行: pip install paddlepaddle paddleocr\n"
                f"详情: {e}"
            )
        except Exception as e:
            raise ValueError(f"OCR兜底也失败: {e}")
    finally:
        doc.close()


# ==================== 类型识别 ====================
def detect_document_type(text: str) -> str:
    """根据文本关键词判断文档类型

    Args:
        text: PDF提取的文本

    Returns:
        "合同" | "发票" | "未知"
    """
    # 先检查合同——用产品购销合同的高区分度关键词
    contract_keywords = [
        "甲方", "乙方", "供方", "需方",
        "购销合同", "销售合同", "采购合同", "买卖合同",
        "签订日期", "违约责任",
        "付款方式", "纠纷",
    ]

    # 发票关键词——去掉「增值税」「税率」等合同也可能出现的词
    invoice_keywords = [
        "发票代码", "发票号码", "电子发票",
        "价税合计", "纳税人识别号",
        "收款人", "复核", "开票人",
        "货物或应税劳务",
    ]

    # 高区分度：合同里必然有甲方/乙方中的至少一个
    has_contract_ab = ("甲方" in text) or ("乙方" in text)
    has_invoice_number = bool(
        re.search(r'发票号码[：:\\s]*\d{8,20}', text)
        or re.search(r'开票人[：:\\s]*\S+', text)
    )

    invoice_score = sum(1 for kw in invoice_keywords if kw in text)
    contract_score = sum(1 for kw in contract_keywords if kw in text)

    # 电子发票特有结构：价税合计 + 开票人
    if has_invoice_number and invoice_score >= 2:
        return "发票"
    # 合同特有结构：甲方+乙方
    if has_contract_ab and contract_score >= 2:
        return "合同"

    # 普通阈值判断
    if invoice_score >= 3:
        return "发票"
    if contract_score >= 2:
        return "合同"

    # 纯发票关键词覆盖
    if invoice_score == 1 and contract_score == 0:
        return "发票"
    if contract_score == 1 and invoice_score == 0 and has_contract_ab:
        return "合同"

    return "未知"


# ==================== 合同解析 ====================
def _extract_contract_parties(text: str, result: dict):
    """统一提取合同中的需方/供方名称

    三级匹配：
      1. 精确模式：甲方（需方）/ 乙方（供方）完整标签
      2. 严格模式：标签后接上下文截断
      3. 宽松兜底：标签后取第一段
    """
    # 定义一组提取方案：(查找标签, 匹配模式, 结果字段名)
    schemes = {
        "需方名称": [
            (r'甲方[（(]需方[）)][：:\\s]*\s*([^\n]{1,60}?)(?:\s+(?:乙方|供方|卖方|地址|电话|联系人))', 1),
            (r'需方[：:\\s]*([^\n]{1,60}?)(?:\s+(?:供方|卖方|地址|电话))', 1),
            (r'甲方[：:\\s]*([^\n]{1,60}?)(?:\s+(?:乙方|地址|电话))', 1),
        ],
        "供方名称": [
            (r'乙方[（(]供方[）)][：:\\s]*\s*([^\n]{1,60}?)(?:\s+(?:合同|甲方|需方|地址|电话))', 1),
            (r'供方[：:\\s]*([^\n]{1,60}?)(?:\s+(?:需方|买方|地址|电话))', 1),
            (r'乙方[：:\\s]*([^\n]{1,60}?)(?:\s+(?:甲方|地址|电话))', 1),
        ],
    }

    for field, patterns in schemes.items():
        if result.get(field):
            continue
        for pat, group_idx in patterns:
            m = re.search(pat, text)
            if m:
                val = m.group(group_idx).strip()
                # 清理尾部杂质（编号、电话等）
                val = re.sub(r'\s+编号[：:].*$', '', val)
                val = re.sub(r'\s+日期[：:]', '', val)
                val = re.sub(r'\s+电话[：:]', '', val)
                result[field] = val.strip()
                break

    # 最终兜底：从甲方/乙方行尾部取公司名
    if not result.get("需方名称"):
        m = re.search(r'甲方[（(]需方[）)][：:\\s]*\s*([^\n]{1,60})', text)
        if not m:
            m = re.search(r'甲方[：:\\s]*\s*([^\n]{1,60})', text)
        if m:
            val = m.group(1).strip()
            val = re.sub(r'\s+合同编号[：:].*$', '', val)
            val = re.sub(r'\s+编号[：:].*$', '', val)
            result["需方名称"] = val.strip()

    if not result.get("供方名称"):
        m = re.search(r'乙方[（(]供方[）)][：:\\s]*\s*([^\n]{1,60})', text)
        if not m:
            m = re.search(r'乙方[：:\\s]*\s*([^\n]{1,60})', text)
        if m:
            val = m.group(1).strip()
            val = re.sub(r'\s+编号[：:].*$', '', val)
            result["供方名称"] = val.strip()

    # 清理尾部多余内容：编号/日期/金额/电话等
    for field in ("需方名称", "供方名称"):
        val = result.get(field, "")
        # 去掉尾部 "           合同编号：..." 或 "                       编号：..."
        val = re.sub(r'\s{3,}.*$', '', val)
        # 去掉尾部 " Total:" / " 金额:" 等（同一行无多余空格的情况）
        val = re.sub(r'\s+(?:Total|RMB|金额|合同金额|日期|电话)[：:].*$', '', val, flags=re.IGNORECASE)
        result[field] = val.strip()


def _extract_contract_products(text: str) -> list:
    """从合同「二、购销内容」表格中提取产品明细

    表格格式（每行一个字段）：
        NO.
        产品名称规格
        品牌
        单位
        数量
        单价
        金额(人民币/元)
        1
                   C3KRS(G7)
        山特
        台
        6
        2824.00
        16944.00
        2
                   B7081(G7)
        ...

    Returns:
        [{"NO": 1, "品名": "C3KRS(G7)", "品牌": "山特", "单位": "台", "数量": 6, "单价": 2824.00, "金额": 16944.00}, ...]
    """
    m = re.search(r'二、购销内容', text)
    if not m:
        return []

    table_start = text.find('NO.', m.start())
    if table_start < 0:
        return []

    table_end = text.find('合计人民币', table_start)
    if table_end < 0:
        table_end = text.find('交货方式', table_start)
    if table_end < 0:
        table_end = text.find('一、', table_start + 100)
    if table_end < 0:
        table_end = len(text)

    table_text = text[table_start:table_end]
    lines = table_text.split('\n')

    # 跳过表头（NO. 到 金额(人民币/元) 共7行）
    data_lines = []
    header_done = False
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if not header_done:
            if '金额' in stripped or '人民币' in stripped:
                header_done = True
            continue
        data_lines.append(stripped)

    # 每7行一组，但品名可能跨多行
    products = []
    i = 0
    while i < len(data_lines):
        # 跳过非数字行
        try:
            seq = int(data_lines[i])
        except ValueError:
            i += 1
            continue

        # 找品牌行位置（从 i+1 开始扫描，第一个匹配品牌关键词的行）
        brand_pos = -1
        for k in range(i + 1, min(i + 15, len(data_lines))):
            line = data_lines[k]
            if line in ('山特', '国产', '松下', '汤浅', 'CSB', 'YUASA') or any(kw in line for kw in ('山特', '国产', '松下', '汤浅', 'CSB', 'YUASA')):
                brand_pos = k
                break
        if brand_pos < 0:
            i += 1
            continue

        # 品名 = 序号后到品牌前的所有行合并
        name = ' '.join(data_lines[i+1:brand_pos]).strip()
        brand = data_lines[brand_pos]

        # 品牌后4行：单位、数量、单价、金额
        if brand_pos + 4 >= len(data_lines):
            i = brand_pos + 1
            continue
        try:
            unit = data_lines[brand_pos + 1]
            qty = int(data_lines[brand_pos + 2].replace(',', ''))
            price = float(data_lines[brand_pos + 3].replace(',', ''))
            amount = float(data_lines[brand_pos + 4].replace(',', ''))
        except (ValueError, IndexError):
            i = brand_pos + 1
            continue

        products.append({
            "NO": seq,
            "品名": name,
            "品牌": brand,
            "单位": unit,
            "数量": qty,
            "单价": price,
            "金额": amount,
        })
        i = brand_pos + 5  # 跳到下一个产品

    return products


def parse_contract(text: str) -> dict:
    """从合同文本中提取关键字段

    Args:
        text: 合同PDF提取的文本

    Returns:
        dict with keys: 合同编号, 需方名称, 供方名称, 合同金额, 合同日期, 商品内容
    """
    result = {
        "合同编号": "",
        "需方名称": "",
        "供方名称": "",
        "合同金额": Decimal('0'),
        "合同日期": "",
        "商品内容": "",
    }

    # --- 合同编号（允许多种格式：含斜杠、含空格、含中文）---
    for pat in [
        r'合同编号[：:\\s]*\s*([A-Za-z0-9\-_/\s]{3,30})',
        r'编号[：:\\s]*\s*([A-Za-z0-9\-_/\s]{3,20})',
    ]:
        m = re.search(pat, text)
        if m:
            result["合同编号"] = m.group(1).strip()
            break

    # --- 日期（多级匹配）---
    for pat in [
        r'签订日期[：:]?\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2})',
        r'签约日期[：:]?\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2})',
        r'日期[：:]?\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2})',
        r'(\d{4}年\d{1,2}月\d{1,2}日)',
        r'(\d{4}-\d{2}-\d{2})',
        r'(\d{4}/\d{1,2}/\d{1,2})',
        r'(\d{4}\.\d{2}\.\d{2})',
    ]:
        m = re.search(pat, text)
        if m:
            result["合同日期"] = m.group(1)
            break

    # 如果还没找到日期，找末尾「日期：2026/5/29」这种
    if not result["合同日期"]:
        m = re.search(r'(?:甲方|乙方)[^]*?日期[：:]?\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2})', text)
        if m:
            result["合同日期"] = m.group(1)

    # 兜底：从合同编号中挖日期
    if not result["合同日期"] and result["合同编号"]:
        contract_no = result["合同编号"]
        # 模式1: 编号末尾的 YYYY/M/D 或 YYYY-M-D（如 ZY-HHJ2026/5/29）
        m = re.search(r'(\d{4}[/-]\d{1,2}[/-]\d{1,2})\s*$', contract_no)
        if m:
            result["合同日期"] = m.group(1)
        # 模式2: 编号中的 YYYYMMDD 8位连续数字（如 JSSHWL-SY2026052807）
        if not result["合同日期"]:
            m = re.search(r'(\d{4})(\d{2})(\d{2})', contract_no)
            if m:
                result["合同日期"] = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"

    # --- 金额（合同专用：优先 Total/RMB 模式 + 大写金额附近模式）---
    result["合同金额"] = _extract_amount(text)

    # --- 需方 / 供方 ---
    _extract_contract_parties(text, result)

    # --- 产品明细（从购销内容表解析 + 通用表格兜底）---
    products = extract_product_lines(text, "合同")
    result["产品明细"] = products
    # 生成商品内容摘要
    if products:
        items = [f"{p['品名']} ×{p['数量']}{p['单位']}" for p in products[:5]]
        result["商品内容"] = "、".join(items)
    else:
        # 兜底：用旧的正则匹配
        for pat in [
            r'(?:货物|商品|产品|标的物|服务)名?称?[：:]\s*([^\n]{2,100})',
            r'(?:规格型号|品名)[：:]\s*([^\n]{2,100})',
        ]:
            m = re.search(pat, text)
            if m:
                result["商品内容"] = m.group(1).strip()
                break
        if not result["商品内容"]:
            m = re.search(r'(?:UPS|电池|不间断电源)[^\n]{0,60}', text)
            if m:
                result["商品内容"] = m.group(0).strip()

    return result


# ==================== 共享金额提取 ====================
def _extract_amount(text: str) -> Decimal:
    """从文本中提取金额（共享于合同/发票解析）

    Args:
        text: 文档文本

    Returns:
        Decimal 金额（2位小数），提取不到返回 Decimal('0.00')
    """
    import re

    # 模式1-5：带标签的金额（优先匹配）
    for pat in [
        r'(?:合同总金额|总金额|合计金额|合同金额|价税合计)[^\d]*[¥￥]?\s*([\d,]+\.?\d*)',
        r'Total[^:]*:\s*RMB\s*[：:]?\s*([\d,]+\.?\d*)',
        r'RMB\s*[：:]?\s*([\d,]+\.?\d*)',
        r'合计[^]*?(?:RMB|元)[^0-9]*([\d,]+\.?\d*)',
        r'(?:人民币|¥|￥)\s*([\d,]+\.\d{2})\s*[元整]',
        r'(?:人民币|¥|￥)\s*([\d,]+\.?\d*)\s*[元整]',
        r'[小写(（][^)）]*[)）]\s*[¥￥]?\s*([\d,]+\.\d{2})',
        r'金额\s*[^\d]*[¥￥]?\s*([\d,]+\.\d{2})',
    ]:
        m = re.search(pat, text)
        if m:
            try:
                val = float(m.group(1).replace(",", ""))
                if val < 1e10:  # 防超长数字污染
                    return to_decimal(val)
            except ValueError:
                pass

    # 模式6-7：RMB 无空格 / Total 模式（合同专用）
    for pat in [
        r'RMB[：: ]?\s*([\d,]+\.?\d*)',
        r'(?:Total|合计金额)[^¥￥]*?RMB[：: ]?\s*([\d,]+\.?\d*)',
        r'[¥￥]\s*([\d,]+\.\d{2})',
        r'(\d[\d,]*\.\d{2})\s*元',
    ]:
        m = re.search(pat, text)
        if m:
            try:
                val = float(m.group(1).replace(",", ""))
                if val < 1e10 and val > 0:
                    return to_decimal(val)
            except ValueError:
                pass

    # 兜底：取最后出现的 ¥ 金额
    amounts = re.findall(r'[¥￥]\s*([\d,]+\.\d{2})', text)
    if amounts:
        try:
            val = float(amounts[-1].replace(",", ""))
            if val < 1e10:
                return to_decimal(val)
        except ValueError:
            pass

    return Decimal('0.00')


# ==================== 发票解析 ====================
def parse_invoice(text: str) -> dict:
    """从发票文本中提取关键字段

    支持增值税专用发票、普通发票、电子发票
    自动合并PDF中可能被拆成单字的连续短行（如「购买方信息」→ 购买方信息）

    Args:
        text: 发票PDF提取的文本

    Returns:
        dict with keys: 发票号码, 开票日期, 销售方名称, 购买方名称, 发票金额
    """
    # 预处理：合并被PDF拆散的连续短行（解决单字分行版式）
    text = _merge_short_lines(text)

    result = {
        "发票号码": "",
        "开票日期": "",
        "销售方名称": "",
        "购买方名称": "",
        "发票金额": Decimal('0'),
    }

    # --- 发票号码（电子发票版式：号码直接跟在标题后，无前缀）---
    # 电子发票PDF文本被拆成单字行，用 DOTALL 跨行匹配
    # 「开票人：」后可能有换行 + 人名，然后才是 20 位数字码
    m = re.search(r'开票人[：:\s]*(?:\S+\s*)?(\d{20})', text, re.DOTALL)
    if m:
        code_num = m.group(1)
        result["发票号码"] = code_num      # 20位全码即为发票号码
    else:
        # 常规前缀模式
        m = re.search(r'发票号码[：:\s]*(\d{8,12})', text)
        if m:
            result["发票号码"] = m.group(1)

    # --- 开票日期 ---
    for pat in [
        r'开票日期[：:]\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2})',
        r'(\d{4}年\d{1,2}月\d{1,2}日)',
        r'(\d{4}-\d{2}-\d{2})',
        r'(\d{4}/\d{2}/\d{2})',
    ]:
        m = re.search(pat, text)
        if m:
            result["开票日期"] = m.group(1)
            break

    # --- 购销方名称（锚点匹配：先找"购买方信息"/"销售方信息"区块）---
    # 电子发票文本布局：
    #   开票人：尚艳丽
    #    26312000002424737701
    #    2026年04月21日
    #    上海科油石油仪器制造有限公司
    #    913101146315823697
    #    上海穗莹科技有限公司
    #    91310120MACM2NAP0J
    #    ...
    #
    # 购买方在顶部信息块：先找"购买方"标签，再找接在后面的公司名
    # 销售方在开票人/日期/代码行下方
    buyer_block = re.search(
        r'购买方[信]?[息]?[：:\s]*\n.*?\n名\s*称[：:]\s*([^\n]{2,40})',
        text, re.DOTALL
    )
    if buyer_block:
        name = buyer_block.group(1).strip()
        if name and name != "名称：" and "名称" not in name:
            result["购买方名称"] = name
    
    seller_block = re.search(
        r'销售方[信]?[息]?[：:\s]*\n.*?\n名\s*称[：:]\s*([^\n]{2,40})',
        text, re.DOTALL
    )
    if seller_block:
        name = seller_block.group(1).strip()
        if name and name != "名称：" and "名称" not in name:
            result["销售方名称"] = name
    
    # 如果上面没取到（电子发票的版式不同），取价税合计后，开票人+数字+日期行下方的第一家公司名
    if not result["购买方名称"] or not result["销售方名称"]:
        # 锚点：开票人 + 20位码 + 日期 + 第一家公司
        m = re.search(r'开票人[：:\s]*(?:\S+\s*\n\s*)?(\d{20})\s*(?:\n\s*|\s+)(20\d{2})[^\n]*\n\s*([^\n]{2,40})', text)
        if m:
            name1 = m.group(3).strip()
            if not result["购买方名称"]:
                result["购买方名称"] = name1
        
        # 第二家公司：跳过税号行（纯数字/字母）后取下一行公司名
        m2 = re.search(r'开票人[：:\s]*(?:\S+\s*\n\s*)?\d{20}\s*(?:\n\s*|\s+)20\d{2}[^\n]*\n\s*[^\n]{2,40}\s*\n\s*\S+\s*\n\s*([^\n]{2,40})', text)
        if m2:
            name2 = m2.group(1).strip()
            if not result["销售方名称"]:
                result["销售方名称"] = name2
        
        # 第三家公司：如果第二家公司不是穗莹（说明版式不同），继续下找
        if result.get("销售方名称") and "穗莹" not in result["销售方名称"]:
            m3 = re.search(r'开票人[^]*?\n\s*[^\n]{2,40}\s*\n\s*\S+\s*\n\s*([^\n]{2,40})', text)
            if m3:
                name3 = m3.group(1).strip()
                if "穗莹" in name3:
                    result["销售方名称"] = name3
    
    # 兜底1：取底部信息区块——价税合计/小写后第三行的公司名
    if not result["销售方名称"]:
        m = re.search(r'小写[）)]?\s*\S+\s+\d{20}\s+(20\d{2}).*?\n\s*([^\n]{2,40})', text)
        if m:
            result["销售方名称"] = m.group(2).strip()

    if not result["购买方名称"]:
        m = re.search(r'购买方[：:]\s*([^\n]{2,40})', text)
        if m:
            result["购买方名称"] = m.group(1).strip()

    if not result["销售方名称"]:
        m = re.search(r'销售方[：:]\s*([^\n]{2,40})', text)
        if m:
            result["销售方名称"] = m.group(1).strip()

    # 兜底2：购买方在公司名行（价税合计附近的上文，取第一家公司名）
    if not result["购买方名称"]:
        names = re.findall(r'名\s*称[：:]\s*([^\n\s]{2,40})', text)
        if names:
            result["购买方名称"] = names[0].strip()

    # 兜底3：从文件名提取客户名（穗莹发票文件命名规则）
    if not result["购买方名称"]:
        pass  # 由主程序从文件名提取

    # --- 发票金额（优先在"价税合计（小写）"附近取，限制最大 9 位）---
    # 优先：价税合计后的金额
    m = re.search(r'(?:价税合计（[^）]*）|小写[）)]?)\s*[¥￥]?\s*([\d,]+\.[\d]{2})', text)
    if not m:
        m = re.search(r'合\s*\n?\s*计\s*\n?\s*[¥￥]?\s*([\d,]+\.[\d]{2})', text)
    if m:
        try:
            val = float(m.group(1).replace(",", ""))
            if val < 1e9 and val > 0:
                result["发票金额"] = to_decimal(val)
        except ValueError:
            pass

    # 如果还没取到，找「小写」后的最后一个¥金额（价税合计）
    if result["发票金额"] == Decimal('0'):
        idx = text.find("小写")
        if idx >= 0:
            tail = text[idx:]
            amounts = re.findall(r'[¥￥]\s*([\d,]+\.[\d]{2})', tail)
            if amounts:
                # 取最后一个 ¥ 金额（价税合计总额）
                last = amounts[-1]
                try:
                    val = float(last.replace(",", ""))
                    if val < 1e9 and val > 0:
                        result["发票金额"] = to_decimal(val)
                except ValueError:
                    pass

    # --- 商品明细（提取发票商品表格）---
    result["商品明细"] = extract_product_lines(text, "发票")
    return result


# ==================== 通用表格行解析（产品名称规格+数量提取）====================

def _detect_table_regions(text: str) -> list:
    """检测PDF文本中可能的表格区域

    分析策略：寻找符合以下特征的行块
    1. 包含「序号/编号」+「品名/产品」+「数量」等表头关键词
    2. 连续多行具有 数字+文本+数字 的混合模式（典型的表格数据行）
    3. 在合同「购销内容」或发票「货物明细」标记附近

    Args:
        text: PDF提取的原始文本

    Returns:
        [(start_line_idx, end_line_idx, context_hint), ...] 表格区域列表
    """
    lines = text.split('\n')
    regions = []

    # 关键词表头标记 → 猜测表区域开始
    table_header_markers = [
        '产品名称', '规格型号', '品名', '货物', '物料', '商品', '项目',
        'NO.', '序', '序号', '编号',
        '数量', '单价', '金额', '品牌',
        '货物或应税劳务',
    ]

    i = 0
    while i < len(lines):
        stripped = lines[i].strip()
        if not stripped:
            i += 1
            continue

        # 检查当前行是否包含表头关键词
        match_score = sum(1 for mk in table_header_markers if mk in stripped)

        # 高置信度表头：行中包含 品名/产品 + 数量/单价/金额 至少两项
        has_name_kw = any(kw in stripped for kw in ('品名', '产品名称', '规格型号', '货物'))
        has_qty_or_price = any(kw in stripped for kw in ('数量', '单价', '金额'))
        has_qty_kw = any(kw in stripped for kw in ('数量', '金额'))
        has_price_kw = any(kw in stripped for kw in ('单价', '金额', '品牌', '单位'))

        if match_score >= 3 or (has_name_kw and has_qty_or_price):
            # 单行满足条件
            pass
        else:
            # 多行表头检测：连续3行中覆盖 品名+数量+单价 三个类别
            has_name_kw = False
            has_qty_kw = False
            has_price_kw = False
            j = i
            # 检查连续最多6行是否包含多列表头
            while j < len(lines) and j < i + 6:
                ls = lines[j].strip()
                if '品名' in ls or '产品名称' in ls or '规格型号' in ls or '货物' in ls or '产品' in ls:
                    has_name_kw = True
                if '数量' in ls:
                    has_qty_kw = True
                if '单价' in ls or '金额' in ls or '品牌' in ls or '单位' in ls:
                    has_price_kw = True
                if has_name_kw and has_qty_kw and has_price_kw:
                    break
                j += 1
            # 附近行有 「序号」+「品牌」+「数量」等组合
            if not (has_name_kw and has_qty_kw and has_price_kw):
                # 更宽松：只看附近是否有NO. + 后续数字数据
                future_data_count = 0
                for k in range(i + 1, min(i + 15, len(lines))):
                    ls = lines[k].strip()
                    if re.search(r'\d', ls) and re.search(r'[\u4e00-\u9fffA-Za-z]', ls):
                        future_data_count += 1
                        if future_data_count >= 2:
                            break
                if 'NO.' in stripped and future_data_count >= 2:
                    has_name_kw = True
                    has_qty_kw = True
                    has_price_kw = True

        if has_name_kw and has_qty_kw and has_price_kw:
            # 找到表格开始行
            start = i
            # 数据行特征：包含数字 + 中文字符/字母
            data_count = 0
            j = i + 1
            # 先跳过剩余的表头行
            while j < len(lines):
                ls = lines[j].strip()
                if not ls:
                    j += 1
                    continue
                # 表头行：纯文本无数字（不是序号和数据行）
                has_num = bool(re.search(r'\d', ls))
                has_text = bool(re.search(r'[\u4e00-\u9fffA-Za-z]', ls))
                # 跳过纯文本行（表头行如 品牌、单位、数量、单价、金额）和纯表头提示行
                # 表头行通常是无数字的纯中文/英文
                # 数据行一定包含数字（序号、型号、数量、金额）
                if has_num:
                    break
                j += 1
            # 数据行计数：从第一个包含数字的行开始
            while j < len(lines):
                ls = lines[j].strip()
                if not ls:
                    j += 1
                    continue
                # 数据区域中任何非空行都是表格单元格
                has_num = bool(re.search(r'\d', ls))
                has_text = bool(re.search(r'[\u4e00-\u9fffA-Za-z]', ls))
                # 表格单元格特征：至少包含数字或文本之一
                if has_num or has_text:
                    data_count += 1
                    j += 1
                elif data_count > 0:
                    # 连续数据行中断（空行或明显非数据行）
                    # 但跳过合计行/空行后继续检查是否有更多数据
                    if '合计' in ls or 'total' in ls.lower():
                        break
                    if data_count >= 6:
                        # 已有足够数据行，遇到空行就结束
                        break
                    else:
                        j += 1
                else:
                    j += 1

            if data_count >= 6:
                end = j - 1
                hint = "购销合同" if any(kw in stripped for kw in ('购销', '合同')) else "发票"
                regions.append((start, end, hint))
                i = end + 1
                continue
        i += 1

    return regions


def _simple_table_parse(text_region: str) -> list:
    """从文本区域中解析表格行（启发式列检测）

    把文本区域按行分割，每行尝试解析为：
        [序号, 名称/规格, 品牌, 单位, 数量, 单价, 金额]

    支持多种行内格式：
        - 紧凑格式：1 C3KRS(G7) 山特 台 6 2824.00 16944.00
        - 松散格式：行首数字+后续字段
        - 品牌丢失格式：1 C3KRS(G7) 台 6 2824.00 16944.00

    Args:
        text_region: 表格区域的文本

    Returns:
        [{"NO": N, "品名": str, "品牌": str, "单位": str,
          "数量": N, "单价": float, "金额": float}, ...]
    """
    lines = text_region.split('\n')
    rows = []

    # 已知品牌列表（UPS行业常见品牌）
    known_brands = ['山特', 'SANTAK', 'APC', '施耐德', '华为', '科华', '科士达',
                    '易事特', '台达', '维谛', 'VERTIV', '艾默生', 'Emerson',
                    '松下', 'Panasonic', '汤浅', 'YUASA', 'CSB', '大力神',
                    '国产', '阳光', '双登', '南都', '理士', '天能', '超威']

    i = 0
    while i < len(lines):
        stripped = lines[i].strip()
        if not stripped:
            i += 1
            continue

        # 尝试提取行首序号（数字）
        seq_match = re.match(r'^(\d{1,3})[.、．\s)\]]*', stripped)
        if not seq_match:
            i += 1
            continue

        seq = int(seq_match.group(1))
        rest = stripped[seq_match.end():].strip()

        if not rest:
            i += 1
            continue

        # 查找品牌位置（品牌在品名后面、单位之前）
        brand_found = None
        brand_list = sorted(known_brands, key=len, reverse=True)
        for bk in brand_list:
            if bk in rest:
                brand_found = bk
                break

        # 拆分字段
        # 单位标记
        unit_marks = ['台', '套', '个', '只', '节', '块', '组', '件', '箱', '批',
                      '米', '根', '条', '公斤', 'kg', 'KW', 'KVA', 'W',
                      'PCS', 'pcs', 'SET', 'set', 'EA', 'ea']

        # 从尾部解析金额+单价+数量
        # 末尾匹配金额: 1,234.56 或 1234.56
        amount_match = re.search(r'(\d{1,3}(?:,\d{3})*\.\d{2})\s*$', rest)
        # 再往前找单价
        price_match = re.search(r'(\d+(?:,\d{3})*\.\d{2})\s+(\d+(?:,\d{3})*\.\d{2})\s*$', rest)

        if amount_match:
            amount_str = amount_match.group(1).replace(',', '')
            try:
                amount = float(amount_str)
            except ValueError:
                amount = 0.0
            before_amount = rest[:amount_match.start()].strip()
        else:
            amount = 0.0
            before_amount = rest

        # 检测单价+数量
        price = 0.0
        qty_found = 0
        unit_found = ''

        # 尝试匹配尾部模式：单价+金额 → 倒数第二个数是单价
        nums_at_end = re.findall(r'(\d+(?:,\d{3})*(?:\.\d+)?)', before_amount)
        if nums_at_end:
            candidates = []
            for ns in nums_at_end:
                try:
                    nv = float(ns.replace(',', ''))
                    if nv < 1e7:
                        candidates.append(nv)
                except ValueError:
                    pass
            # 常见顺序: ... 数量 单价 金额
            if len(candidates) >= 3:
                qty_found = int(candidates[-3])
                price = candidates[-2]
                # 校验：数量x单价≈金额
                if abs(qty_found * price - amount) > 0.05 and abs(qty_found * price) > 0:
                    pass  # 不一致也保留，可能不是完美对应
            elif len(candidates) >= 2:
                # 可能只有 数量+金额
                qty_found = int(candidates[-2])
                price = candidates[-1] if amount > 0 else 0
            elif len(candidates) == 1:
                qty_found = int(candidates[0])
                price = 0.0

            # 从字段中移除尾部数字，回到名称区域
            name_area = before_amount
            for ns in nums_at_end:
                name_area = name_area.rstrip()
                # 从末尾移除数字
                name_area = re.sub(
                    r'\s*' + re.escape(ns.replace(',', '').replace('.', '\.')) + r'\s*$',
                    '', name_area
                )

        # 提取单位
        for um in unit_marks:
            if um in name_area:
                # 单位通常在名称/品牌之后的独立字段
                # 找离品牌/名称最近的位置
                um_pos = name_area.rfind(um)
                # 如果单位在字符串尾部或倒数第二个位置，优先提取
                tail = name_area[um_pos:].strip()
                # 检查尾部长度
                if len(tail) <= 6:  # 单位及其前后空白
                    unit_found = tail.strip()
                    name_area = name_area[:um_pos].strip()
                    break

        # 拆分名称和品牌
        name_part = name_area
        if brand_found:
            brand_pos = name_part.rfind(brand_found)
            if brand_pos >= 0:
                name_part = name_part[:brand_pos].strip()
        else:
            brand_found = ''

        # 清理名称部分多余空白
        name_part = re.sub(r'\s+', ' ', name_part).strip()

        rows.append({
            "NO": seq,
            "品名": name_part or rest[:30],
            "品牌": brand_found or '',
            "单位": unit_found or '',
            "数量": qty_found,
            "单价": round(price, 2),
            "金额": round(amount, 2),
        })
        i += 1

    return rows


def _extract_invoice_items(text: str) -> list:
    """从发票文本中提取商品明细行

    增值税电子发票/纸质发票的表格通常包含：
        货物或应税劳务名称  数量  单位  单价  金额

    支持两种版式：
        - 单行：品名 数量 单位 单价 金额（一行一条）
        - 多行：每字段独立行（5行一组）

    Args:
        text: 发票提取文本（已合并短行）

    Returns:
        [{"品名": str, "数量": N, "单位": str, "单价": float, "金额": float}, ...]
    """
    items = []

    # 方法0：竖排单列格式（电子发票PDF文本提取）
    # 特征：开票人后的数据行以 * 开头，是竖排格式独有的模式
    _vertical_idx = text.find('开票人')
    if _vertical_idx >= 0:
        _after = text[_vertical_idx + 3:]
        _lines = [l.strip() for l in _after.split('\n') if l.strip()]
        # 检查竖排格式：有一行以 * 开头标记商品名
        if any(l.startswith('*') for l in _lines):
            for _j, _l in enumerate(_lines):
                if _l.startswith('*'):
                    items = _parse_vertical_items(_lines[_j:])
                    break

    # 方法1：在「货物或应税劳务名称」标记后找数据
    if not items:
        for marker in ['货物或应税劳务', '货物及应税劳务', '项目名称', '货物名称']:
            idx = text.find(marker)
            if idx >= 0:
                # 从标记之后开始扫描
                after_marker = text[idx + len(marker):]
                lines = after_marker.split('\n')

                # 先跳过表头行（数量、单位、单价、金额等）
                body_lines = []
                header_done = False
                for line in lines:
                    s = line.strip()
                    if not s:
                        continue
                    if not header_done:
                        # 跳过表头（纯中文/英文关键词行）
                        if s in ('数量', '单位', '单价', '金额', '名称', '税额', '税率',
                                 '规格型号', '品牌', '序号', 'NO.', '货物或应税劳务名称'):
                            continue
                        # 跳过表头行（含关键词的长行）
                        if any(kw in s for kw in ('数量', '单价', '金额', '单位', '名称')):
                            if not re.search(r'\d', s):
                                continue
                        # 所有剩余行都进入数据区（已过表头标记）
                        header_done = True
                        body_lines.append(s)
                        continue
                    # 进入数据区域后收集所有行
                    body_lines.append(s)

                if not body_lines:
                    continue

                # 尝试判断是多行版式还是单行版式
                pure_num_count = sum(1 for s in body_lines if re.match(r'^[\d,.¥￥]+$', s))
                pure_text_count = sum(1 for s in body_lines if re.match(r'^[\u4e00-\u9fffA-Za-z]+$', s))
                mixed_count = sum(1 for s in body_lines if re.search(r'\d', s) and re.search(r'[\u4e00-\u9fffA-Za-z]', s))

                if pure_num_count >= pure_text_count + mixed_count:
                    items = _parse_multi_line_rows(body_lines)
                else:
                    for s in body_lines:
                        item = _parse_invoice_item_line(s)
                        if item:
                            items.append(item)

                if items:
                    break

    # 方法2：无标记时，尝试用通用表格解析
    if not items:
        regions = _detect_table_regions(text)
        for start, end, hint in regions:
            region_text = '\n'.join(text.split('\n')[start:end + 1])
            rows = _simple_table_parse(region_text)
            if len(rows) > len(items):
                items = rows

    # 方法3：产品关键词兜底
    if not items:
        items = _extract_product_hints(text)

    return items


def _parse_multi_line_rows(lines: list) -> list:
    """解析多行版式发票数据行

    每行一个字段，5行一组：
        0: 品名（文本，可能包含型号）
        1: 数量（纯数字）
        2: 单位（纯文本，如 台/节/个）
        3: 单价（数字，xxx.xx）
        4: 金额（数字，xxx.xx）

    Args:
        lines: 数据行列表（已跳过表头）

    Returns:
        [{"品名": str, "数量": N, "单位": str, "单价": float, "金额": float}, ...]
    """
    items = []
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        # 跳过合计行
        if '合计' in s or 'total' in s.lower() or '小计' in s:
            break
        # 跳过纯金额行（如 ¥20100.00）
        if re.match(r'^[¥￥]', s):
            i += 1
            continue

        # 假设当前行是品名
        name = s
        # 检查后续是否有4行（数量、单位、单价、金额）
        if i + 4 >= len(lines):
            break

        qty_str = lines[i + 1].strip()
        unit_str = lines[i + 2].strip()
        price_str = lines[i + 3].strip()
        amount_str = lines[i + 4].strip()

        # 验证模式：第1行应是数字（数量），第3行和第4行应是数字
        qty = 0
        try:
            qty = int(float(qty_str.replace(',', '')))
        except (ValueError, AttributeError):
            # 如果数量行不是数字，可能格式不对，尝试匹配其他
            pass

        # 即使数量解析失败，如果品名看起来合理也保留
        if qty == 0 and not re.search(r'[\u4e00-\u9fffA-Za-z]', name):
            # 品名也不含文本 → 可能是序号或其他非数据行
            i += 1
            continue

        price = 0.0
        amount = 0.0

        # 尝试解析单价和金额
        price_m = re.search(r'([\d,]+\.?\d*)', price_str)
        if price_m:
            try:
                price = float(price_m.group(1).replace(',', ''))
            except ValueError:
                pass

        amount_m = re.search(r'([\d,]+\.?\d*)', amount_str)
        if amount_m:
            try:
                amount = float(amount_m.group(1).replace(',', ''))
            except ValueError:
                pass

        # 单位：取纯文本（去除数字）
        unit = re.sub(r'[\d\s]', '', unit_str).strip()

        items.append({
            "品名": name,
            "数量": qty,
            "单位": unit,
            "单价": round(price, 2),
            "金额": round(amount, 2),
        })
        i += 5  # 跳过已处理的5行

    return items


def _parse_vertical_items(lines: list) -> list:
    """解析竖排单列格式发票明细

    电子发票PDF文本提取后为竖排单列格式，每项字段依次为：
        品名(*开头) → [规格型号] → 税率 → [单位] → 金额 → 税额 → 单价 → 数量

    Args:
        lines: 数据行列表（已去除空行及表头，首行为 * 开头项）

    Returns:
        [{"品名": str, "规格型号": str, "税率": str, "单位": str,
          "数量": int, "单价": float, "金额": float, "税额": float}, ...]
    """
    _UNITS = {'台', '套', '只', '个', '项', '次', '节', '组'}

    def _is_numeric(s: str) -> bool:
        try:
            float(s)
            return True
        except (ValueError, TypeError):
            return False

    def _looks_like_spec(s: str) -> bool:
        """判断文本是否像规格型号（而非品名续行）"""
        if '*' in s:
            return False
        # 纯字母数字+常见符号 → 规格型号
        if re.match(r'^[A-Za-z0-9/\-\.\s\(\)]+$', s):
            return True
        # 中英文混合但含较多字母数字 → 如"科华RS485Y3"
        alnum_ascii = sum(1 for c in s if c.isalnum() and ord(c) < 128)
        return alnum_ascii >= 4 and len(s) >= 4

    items = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.startswith('*'):
            i += 1
            continue

        # 1. 品名（*开头）
        name = line
        i += 1
        spec = ''

        # 收集品名与税率之间的中间行
        while i < len(lines):
            cur = lines[i]
            if re.match(r'^\d+%$', cur):      # 税率 → 中断
                break
            if cur in _UNITS:                  # 单位 → 中断
                break
            if _is_numeric(cur):               # 数字区域 → 中断
                break
            if cur.startswith('*'):            # 下一项 → 中断
                break
            # 非特殊行：首次为规格型号，其余为品名续行
            if not spec and _looks_like_spec(cur):
                spec = cur
            else:
                name += cur
            i += 1

        # 2. 税率
        tax_rate = ''
        if i < len(lines) and re.match(r'^\d+%$', lines[i]):
            tax_rate = lines[i]
            i += 1

        # 3. 单位（可选，服务类项目无单位）
        unit = ''
        if i < len(lines) and lines[i] in _UNITS:
            unit = lines[i]
            i += 1

        # 4. 数字区域：金额 税额 单价 数量
        nums = []
        while i < len(lines):
            try:
                nums.append(float(lines[i]))
                i += 1
            except (ValueError, TypeError):
                break

        if len(nums) >= 4:
            amount, tax_amount, unit_price, qty = nums[0], nums[1], nums[2], int(nums[3])
        elif len(nums) == 3:
            amount, tax_amount, unit_price, qty = nums[0], nums[1], nums[2], 1
        elif len(nums) == 2:
            amount, tax_amount, unit_price, qty = nums[0], nums[1], nums[0], 1
        elif len(nums) == 1:
            amount, tax_amount, unit_price, qty = nums[0], 0.0, nums[0], 1
        else:
            amount = tax_amount = unit_price = 0.0
            qty = 1

        items.append({
            "品名": name,
            "规格型号": spec,
            "税率": tax_rate,
            "单位": unit,
            "数量": qty,
            "单价": round(unit_price, 2),
            "金额": round(amount, 2),
            "税额": round(tax_amount, 2),
        })

    return items


def _parse_invoice_item_line(line: str) -> dict:
    """解析单条发票商品行

    支持格式：
        1 C3KRS(G7) 台 6 2824.00 16944.00
        C3KRS(G7) 台 6 2824.00
        UPS不间断电源 台 2 3500.00 7000.00

    Args:
        line: 单行文本

    Returns:
        解析后的商品行 dict 或 None
    """
    s = line.strip()
    if not s:
        return None
    if len(s) < 4:
        return None

    # 提取行首序号（可选）
    seq_match = re.match(r'^(\d{1,3})[.、．\s)\]]*', s)
    if seq_match:
        seq = int(seq_match.group(1))
        body = s[seq_match.end():].strip()
    else:
        body = s

    if not body:
        return None

    # 查找末尾金额（必须有小数点后2位）
    amount_match = re.search(r'(\d{1,3}(?:,\d{3})*\.\d{2})\s*$', body)
    amount = 0.0
    price = 0.0
    qty = 0
    unit = ''

    if amount_match:
        try:
            amount = float(amount_match.group(1).replace(',', ''))
        except ValueError:
            amount = 0.0
        before_amt = body[:amount_match.start()].strip()
    else:
        before_amt = body

    # 查找倒数第二个数字作为单价，倒数第三个作为数量
    nums = re.findall(r'(\d+(?:,\d{3})*(?:\.\d+)?)', before_amt)
    if nums:
        clean_nums = []
        for ns in nums:
            try:
                nv = float(ns.replace(',', ''))
                if nv < 1e7:
                    clean_nums.append(nv)
            except ValueError:
                pass

        if len(clean_nums) >= 3:
            qty = int(clean_nums[-3])
            price = clean_nums[-2]
            # 移除这些数字，剩下的是品名+单位
        elif len(clean_nums) == 2:
            qty = int(clean_nums[-2])
            price = clean_nums[-1]
        elif len(clean_nums) == 1:
            qty = int(clean_nums[0])

        # 名称区域 = 去掉尾部数字
        name_area = before_amt
        for ns in nums:
            name_area = re.sub(
                r'\s*' + re.escape(ns.replace(',', '').replace('.', '\.')) + r'\s*$',
                '', name_area
            ).strip()
    else:
        name_area = before_amt

    # 提取单位
    unit_marks = ['台', '套', '个', '只', '节', '块', '组', '件', '箱']
    for um in unit_marks:
        pos = name_area.rfind(um)
        if pos >= 0 and pos + len(um) >= len(name_area) - 1:
            unit = um
            name_area = name_area[:pos].strip()
            break
    # 如果没找到单位，尝试在名称后找英文单位
    if not unit:
        um_en = re.search(r'\b(PCS|pcs|EA|ea|SET|set|PC|pc)\b', name_area)
        if um_en:
            unit = um_en.group(1).upper()
            name_area = name_area[:um_en.start()].strip()

    # 清理名称
    name_area = re.sub(r'\s+', ' ', name_area).strip()

    # 有效检查：至少要有品名
    if not name_area:
        return None

    # 排除纯数字/单位行
    if re.match(r'^[\d\s,.]+$', name_area):
        return None

    return {
        "品名": name_area,
        "数量": qty,
        "单位": unit,
        "单价": round(price, 2),
        "金额": round(amount, 2),
    }


def _extract_product_hints(text: str) -> list:
    """从文本中提取所有像产品名称的行（通用兜底）

    查找匹配 UPS 行业产品名模式的行：
        - 包含 UPS / 蓄电池 / 电池柜 / 不间断电源 关键词
        - 包含产品型号模式（字母+数字组合）
        并尝试提取行中的数量数字

    Args:
        text: 文档文本

    Returns:
        [{"品名": str, "数量": N, "单位": str, "金额": 0.0}, ...]
    """
    items = []
    product_patterns = [
        'UPS', '不间断电源', '蓄电池', '电池柜', '电池组',
        '电源', '逆变器', '充电器',
    ]

    # 产品型号模式：C3KRS、UPS-1000A、B7081、SURT2000XLICH 等
    model_pattern = re.compile(
        r'(?:[A-Z]{2,}[\d\-][A-Za-z0-9\-/().]*|[\d]{2,}[A-Z]{2,}[A-Za-z0-9\-]*)'
    )

    lines = text.split('\n')
    for line in lines:
        s = line.strip()
        if not s or len(s) > 100 or len(s) < 5:
            continue

        # 检查是否包含产品关键词或型号
        has_product_kw = any(kw in s for kw in product_patterns)
        has_model = bool(model_pattern.search(s))

        if not (has_product_kw or has_model):
            continue

        # 提取数量
        qty = 0
        qty_match = re.search(r'(?:数量|×|[*xX])\s*(\d+)\b', s)
        if qty_match:
            qty = int(qty_match.group(1))
        else:
            # 独立数字（3-4位以下可能为数量，不是金额）
            nums = re.findall(r'\b(\d{1,3})\b', s)
            for n in nums:
                nv = int(n)
                if 1 <= nv <= 500:
                    qty = nv
                    break

        # 提取金额（如果有）
        amount = 0.0
        amt_match = re.search(r'[¥￥]?\s*(\d+(?:,\d{3})*\.\d{2})', s)
        if amt_match:
            try:
                amount = float(amt_match.group(1).replace(',', ''))
            except ValueError:
                pass

        items.append({
            "品名": s[:50],  # 完整行作为品名，截断过长行
            "数量": qty,
            "单位": '',
            "单价": 0,
            "金额": round(amount, 2),
        })

    # 去重（基于品名前20字相同）
    seen = set()
    deduped = []
    for it in items:
        key = it["品名"][:20]
        if key not in seen:
            seen.add(key)
            deduped.append(it)

    return deduped


def extract_product_lines(text: str, doc_type: str = "合同") -> list:
    """从PDF文本中提取所有产品名称规格和数量明细（统一入口）

    根据文档类型选择解析策略：
        - 合同：优先用购销内容表解析 → 通用表格解析 → 产品关键词兜底
        - 发票：商品明细表解析 → 产品关键词兜底

    Args:
        text: PDF提取的文本
        doc_type: "合同" | "发票" 文档类型

    Returns:
        [{"NO": N, "品名": str, "品牌": str, "单位": str,
          "数量": N, "单价": float, "金额": float}, ...]
    """
    if not text or not text.strip():
        return []

    products = []

    if doc_type == "合同":
        # 合同优先用购销内容表解析
        products = _extract_contract_products(text)

        # 如果购销内容表没取到，用通用表格解析
        if not products:
            regions = _detect_table_regions(text)
            for start, end, hint in regions:
                region_text = '\n'.join(text.split('\n')[start:end + 1])
                rows = _simple_table_parse(region_text)
                if len(rows) > len(products):
                    products = rows

        # 如果还是没取到，用产品关键词兜底
        if not products:
            hints = _extract_product_hints(text)
            # 取前5个最有意义的行
            products = [{"NO": i + 1, **h} for i, h in enumerate(hints[:5])]

    elif doc_type == "发票":
        # 发票取商品明细
        items = _extract_invoice_items(text)

        # 用通用表格解析再试一次
        if not items:
            regions = _detect_table_regions(text)
            for start, end, hint in regions:
                region_text = '\n'.join(text.split('\n')[start:end + 1])
                rows = _simple_table_parse(region_text)
                if len(rows) > len(items):
                    items = rows

        # 产品关键词兜底
        if not items:
            hints = _extract_product_hints(text)
            items = hints[:5]

        products = [{"NO": i + 1, **it} for i, it in enumerate(items)]

    return products


# ==================== 角色判断 ====================
def determine_role(contract_data: dict, company_name: str) -> tuple:
    """判断我司在合同中的角色

    Args:
        contract_data: parse_contract 返回的合同数据
        company_name: 我司名称

    Returns:
        (角色: "销售方"|"购买方"|"未知", 方向: "应收"|"应付"|"未知")
    """
    supplier = contract_data.get("供方名称", "")
    buyer = contract_data.get("需方名称", "")
    content = contract_data.get("商品内容", "")

    # 精确匹配
    if company_name and company_name in supplier:
        return ("销售方", "应收")
    if company_name and company_name in buyer:
        return ("购买方", "应付")

    # 模糊匹配（公司简称/核心词）
    short_names = [
        company_name.replace("有限公司", "").replace("科技", "").replace("上海", "").strip(),
        company_name.split("有限公司")[0].strip() if "有限公司" in company_name else "",
    ]
    for sn in short_names:
        if sn and (sn in supplier):
            return ("销售方", "应收")
        if sn and (sn in buyer):
            return ("购买方", "应付")

    # 反向匹配：供应商/买方名称是否包含在我司名中
    if supplier and supplier in company_name:
        return ("销售方", "应收")
    if buyer and buyer in company_name:
        return ("购买方", "应付")

    return ("未知", "未知")


# ==================== 测试入口 ====================
if __name__ == "__main__":
    # --- 测试短行合并 ---
    single_char_text = (
        "购\n买\n方\n信\n息\n开票人：尚艳丽\n"
        "26312000002424737701\n"
        "2026年04月21日\n"
        "上海科油石油仪器制造有限公司\n"
        "913101146315823697\n"
        "上海穗莹科技有限公司\n"
        "91310120MACM2NAP0J"
    )
    merged = _merge_short_lines(single_char_text)
    assert "购买方信息" in merged, f"短行合并失败: 合并后找不到'购买方信息'，实际为: {merged[:60]}"
    assert "上海科油石油仪器制造有限公司" in merged, "短行合并误吞了公司名"
    assert "上海穗莹科技有限公司" in merged, "短行合并误吞了公司名"
    assert "26312000002424737701" in merged, "短行合并误吞了数字"
    print("✅ 短行合并测试通过")

    # --- 测试带短行的发票解析 ---
    invoice = parse_invoice(single_char_text)
    assert invoice["购买方名称"] == "上海科油石油仪器制造有限公司", (
        f"发票购买方解析失败: {invoice['购买方名称']}"
    )
    assert invoice["销售方名称"] == "上海穗莹科技有限公司", (
        f"发票销售方解析失败: {invoice['销售方名称']}"
    )
    assert invoice["发票号码"] == "26312000002424737701", (
        f"发票号码错误: {invoice['发票号码']}"
    )
    assert invoice["开票日期"] == "2026年04月21日", (
        f"开票日期错误: {invoice['开票日期']}"
    )
    print(f"✅ 短行发票解析通过: 购买方={invoice['购买方名称']}, 销售方={invoice['销售方名称']}")

    # --- 测试文档类型识别 ---
    invoice_text = "发票代码123456789012 发票号码87654321 开票日期2026-05-01 购买方名称：上海穗莹科技有限公司"
    contract_text = "合同编号HT-2026-001 甲方：南京XX科技 乙方：上海穗莹科技有限公司 合同金额：¥48000"
    contract_with_tax = "合同编号ZY-HHJ2026/5/29 甲方（需方）：上海穗莹科技有限公司 乙方（供方）：上海臻宇电子有限责任公司 Total: RMB37596.00（含13%增值税）"

    assert detect_document_type(invoice_text) == "发票", "发票识别失败"
    assert detect_document_type(contract_text) == "合同", "合同识别失败"
    assert detect_document_type(contract_with_tax) == "合同", "含增值税合同识别失败（误判为发票）"
    print("✅ 类型识别测试通过")

    # --- 测试合同解析 ---
    contract = parse_contract(contract_text)
    assert contract["合同编号"] == "HT-2026-001"
    assert abs(contract["合同金额"] - 48000) < 0.01
    print(f"✅ 合同解析测试通过: {contract}")

    # --- 测试含增值税合同 ---
    c2 = parse_contract(contract_with_tax)
    assert c2["合同编号"] == "ZY-HHJ2026/5/29", f"合同编号错误: {c2['合同编号']}"
    assert abs(c2["合同金额"] - 37596) < 0.01, f"金额错误: {c2['合同金额']}"
    assert c2["需方名称"] == "上海穗莹科技有限公司", f"需方名称: {c2['需方名称']}"
    assert c2["供方名称"] == "上海臻宇电子有限责任公司", f"供方名称: {c2['供方名称']}"
    print(f"✅ 含增值税合同解析通过: {c2}")

    # --- 测试发票解析 ---
    invoice = parse_invoice(invoice_text)
    assert invoice["发票号码"] == "87654321"
    print(f"✅ 发票解析测试通过: {invoice}")

    # --- 测试角色判断 ---
    role, direction = determine_role(contract, "上海穗莹科技有限公司")
    assert role in ("销售方", "购买方")
    print(f"✅ 角色判断: {role} → {direction}")

    print("\n🎉 所有解析器测试通过！")
