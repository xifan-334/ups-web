#!/usr/bin/env python3
"""
UPS销售管理系统 - 配置常量
公司：上海穗莹科技有限公司
"""

import os

# ==================== 应用信息 ====================
APP_VERSION = "v2.1"

# ==================== 公司信息 ====================
COMPANY_NAME = "上海穗莹科技有限公司"
COMPANY_SHORT = "穗莹科技"

# ==================== 文件路径 ====================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
EXCEL_PATH = os.path.join(BASE_DIR, "UPS业务管理.xlsx")
PRODUCT_EXCEL = os.path.join(BASE_DIR, "产品价格表.xlsx")
ARCHIVE_DIR = os.path.join(BASE_DIR, "归档")
CONTRACT_ARCHIVE = os.path.join(ARCHIVE_DIR, "合同")
INVOICE_ARCHIVE = os.path.join(ARCHIVE_DIR, "发票")
QUOTATION_DIR = os.path.join(BASE_DIR, "报价单")
RECONCILIATION_DIR = os.path.join(BASE_DIR, "对账单")
CONTRACT_DIR = os.path.join(BASE_DIR, "合同")
LOG_DIR = os.path.join(BASE_DIR, "logs")
BACKUP_DIR = os.path.join(BASE_DIR, "backup")

# ==================== Excel Sheet名称 ====================
SHEET_CONTRACTS = "合同台账"
SHEET_INVOICES = "发票台账"
SHEET_SUMMARY = "应收应付汇总"
SHEET_PRODUCTS = "产品价格表"
SHEET_CLIENTS = "客户信息"
SHEET_PAYMENTS = "收款记录"

# ==================== 合同台账列 ====================
CONTRACT_COLUMNS = [
    "合同编号", "文件路径", "我方角色", "对方名称",
    "合同金额", "合同日期", "商品内容",
    "方向", "已开票金额", "开票状态", "备注",
    "已收金额", "回款状态"
]

# ==================== 发票台账列 ====================
INVOICE_COLUMNS = [
    "发票号码", "开票日期", "关联合同编号",
    "发票金额", "我方角色", "对方名称",
    "销账标记", "文件路径"
]

# ==================== 汇总表列 ====================
SUMMARY_COLUMNS = [
    "客户/供应商", "应收合计", "应付合计",
    "已开票合计", "未开票", "已收票", "未收票", "净额", "回款率"
]

# ==================== 收款记录列 ====================
PAYMENT_COLUMNS = [
    "收款编号", "合同编号", "收款日期", "收款金额", "付款方式", "备注"
]

# ==================== 产品价格表列 ====================
PRODUCT_COLUMNS = [
    "产品型号", "规格", "单价", "功率(W)", "库存数量", "安全库存", "备注", "类别"
]

# ==================== 客户信息列 ====================
CLIENT_COLUMNS = [
    "客户名称", "联系人", "电话", "邮箱", "地址", "备注", "创建日期"
]

# ==================== UI配置 ====================
WINDOW_TITLE = f"{COMPANY_NAME} — UPS销售管理系统"
WINDOW_SIZE = "1200x800"
APPEARANCE_MODE = "dark"
COLOR_THEME = "dark-blue"

# ==================== 需要创建的目录 ====================
REQUIRED_DIRS = [
    ARCHIVE_DIR, CONTRACT_ARCHIVE, INVOICE_ARCHIVE,
    QUOTATION_DIR, RECONCILIATION_DIR, CONTRACT_DIR, LOG_DIR, BACKUP_DIR
]

# ==================== 电池配置 ====================
BATTERY_CONFIG = {
    "voltage_v": 12,           # 电池电压(V)
    "capacity_ah": 100,         # 单块容量(Ah)
    "efficiency": 0.85,         # 逆变效率
    "unit_price": 800,          # 电池单价(元)
    "spec": "12V 100Ah 铅酸蓄电池",
}

# ==================== 运费默认值 ====================
DEFAULT_FREIGHT = 500  # 默认运费（元）

# ==================== 字体路径（ReportLab PDF中文支持） ====================
_PROJECT_DIR = os.path.normpath(os.path.join(BASE_DIR, '..'))
FONT_PATHS = [
    os.path.join(_PROJECT_DIR, 'static', 'fonts', 'SourceHanSansCN-Regular.otf'),  # 项目内置思源黑体（部署到Linux无乱码）
    "/mnt/c/Windows/Fonts/msyh.ttc",        # WSL路径（fallback）
    "C:/Windows/Fonts/msyh.ttc",             # Windows路径（fallback）
    "/usr/share/fonts/truetype/msyh.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
]

# ==================== 产品初始化模板（首次运行时预填到Excel） ====================
DEFAULT_PRODUCTS = [
    {"产品型号": "UPS-500A", "规格": "500VA/300W 后备式", "单价": 1500, "功率(W)": 300, "库存数量": 20, "安全库存": 10, "备注": "小型办公", "类别": "UPS主机"},
    {"产品型号": "UPS-1000A", "规格": "1000VA/600W 在线互动式", "单价": 2800, "功率(W)": 600, "库存数量": 15, "安全库存": 8, "备注": "中小型服务器", "类别": "UPS主机"},
    {"产品型号": "UPS-2000A", "规格": "2000VA/1200W 在线式", "单价": 5800, "功率(W)": 1200, "库存数量": 5, "安全库存": 5, "备注": "机房级", "类别": "UPS主机"},
    {"产品型号": "电池-12V100AH", "规格": "12V 100Ah 铅酸", "单价": 800, "功率(W)": 0, "库存数量": 3, "安全库存": 10, "备注": "配套蓄电池", "类别": "蓄电池"},
    {"产品型号": "A4电池柜", "规格": "", "单价": 260, "功率(W)": 0, "库存数量": 0, "安全库存": 0, "备注": "可装4节电池", "类别": "电池柜"},
    {"产品型号": "A8电池柜", "规格": "", "单价": 300, "功率(W)": 0, "库存数量": 0, "安全库存": 0, "备注": "可装8节电池", "类别": "电池柜"},
    {"产品型号": "A16电池柜", "规格": "", "单价": 500, "功率(W)": 0, "库存数量": 0, "安全库存": 0, "备注": "可装16节电池", "类别": "电池柜"},
    {"产品型号": "A32电池柜", "规格": "", "单价": 1100, "功率(W)": 0, "库存数量": 0, "安全库存": 0, "备注": "可装32节电池", "类别": "电池柜"},
]
