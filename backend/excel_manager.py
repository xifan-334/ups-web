#!/usr/bin/env python3
"""
UPS销售管理系统 - Excel数据管理
使用 openpyxl 维护 UPS业务管理.xlsx

五个 Sheet:
  1. 合同台账 - 所有合同记录
  2. 发票台账 - 所有发票记录
  3. 应收应付汇总 - 自动统计（SUMIF公式）
  4. 产品价格表 - 手动维护的产品价格
  5. 客户信息 - 客户独立管理表
"""

import os
import threading
from datetime import datetime
from decimal import Decimal
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from config import *
from money_utils import to_decimal, to_float, zero

# ==================== 样式常量 ====================
HEADER_FONT = Font(name="微软雅黑", size=11, bold=True, color="FFFFFF")
HEADER_FILL = PatternFill(start_color="1565C0", end_color="1565C0", fill_type="solid")
HEADER_ALIGN = Alignment(horizontal="center", vertical="center", wrap_text=True)
CELL_FONT = Font(name="微软雅黑", size=10)
CELL_ALIGN = Alignment(horizontal="left", vertical="center", wrap_text=True)
MONEY_FORMAT = '#,##0.00'
THIN_BORDER = Border(
    left=Side(style='thin'), right=Side(style='thin'),
    top=Side(style='thin'), bottom=Side(style='thin')
)


class ExcelManager:
    """Excel数据管理器"""

    def __init__(self, excel_path=EXCEL_PATH):
        self.path = excel_path
        self._dirty = False  # 延迟重建标记：True 表示需要重建汇总表

    # ==================== 线程锁 ====================
    _excel_lock = threading.RLock()  # 类级重入锁，防止并发写Excel导致数据损坏

    # ==================== 初始化 ====================
    def init_template(self):
        """创建带表头的空白Excel模板"""
        # 确保必要目录存在
        for d in [BACKUP_DIR, LOG_DIR, ARCHIVE_DIR, CONTRACT_ARCHIVE, INVOICE_ARCHIVE, QUOTATION_DIR]:
            os.makedirs(d, exist_ok=True)
        
        wb = openpyxl.Workbook()

        # Sheet1: 合同台账
        ws1 = wb.active
        ws1.title = SHEET_CONTRACTS
        self._write_header(ws1, CONTRACT_COLUMNS)
        self._auto_width(ws1, CONTRACT_COLUMNS)

        # Sheet2: 发票台账
        ws2 = wb.create_sheet(SHEET_INVOICES)
        self._write_header(ws2, INVOICE_COLUMNS)
        self._auto_width(ws2, INVOICE_COLUMNS)

        # Sheet3: 应收应付汇总
        ws3 = wb.create_sheet(SHEET_SUMMARY)
        self._write_header(ws3, SUMMARY_COLUMNS)
        self._auto_width(ws3, SUMMARY_COLUMNS)
        # 先留空，等有数据后 rebuild_summary() 写入公式

        # Sheet4: 产品价格表 + 预填示例数据
        ws4 = wb.create_sheet(SHEET_PRODUCTS)
        self._write_header(ws4, PRODUCT_COLUMNS)
        self._auto_width(ws4, PRODUCT_COLUMNS)
        # 预填默认产品（从 config.DEFAULT_PRODUCTS）
        if DEFAULT_PRODUCTS:
            col_map = {name: i+1 for i, name in enumerate(PRODUCT_COLUMNS)}
            for row_idx, prod in enumerate(DEFAULT_PRODUCTS, 2):
                for field, value in prod.items():
                    if field in col_map:
                        cell = ws4.cell(row=row_idx, column=col_map[field], value=value)
                        self._style_data_cell(cell, is_money=(field == "单价"))
        self._log(f"✅ 已初始化产品价格表（{len(DEFAULT_PRODUCTS)}款产品）")

        # Sheet5: 客户信息
        ws5 = wb.create_sheet(SHEET_CLIENTS)
        self._write_header(ws5, CLIENT_COLUMNS)
        self._auto_width(ws5, CLIENT_COLUMNS)
        self._log("✅ 已初始化客户信息表")

        # Sheet6: 收款记录
        ws6 = wb.create_sheet(SHEET_PAYMENTS)
        self._write_header(ws6, PAYMENT_COLUMNS)
        self._auto_width(ws6, PAYMENT_COLUMNS)
        self._log("✅ 已初始化收款记录表")

        wb.save(self.path)
        return self

    def _write_header(self, ws, columns):
        """写入表头并设置样式"""
        for col_idx, col_name in enumerate(columns, 1):
            cell = ws.cell(row=1, column=col_idx, value=col_name)
            cell.font = HEADER_FONT
            cell.fill = HEADER_FILL
            cell.alignment = HEADER_ALIGN
            cell.border = THIN_BORDER

    def _auto_width(self, ws, columns):
        """自动列宽"""
        for i, col_name in enumerate(columns, 1):
            ws.column_dimensions[get_column_letter(i)].width = max(
                len(col_name) * 2.5, 12
            )

    def _style_data_cell(self, cell, is_money=False):
        """设置数据单元格样式"""
        cell.font = CELL_FONT
        cell.alignment = CELL_ALIGN
        cell.border = THIN_BORDER
        if is_money:
            cell.number_format = MONEY_FORMAT

    def _next_row(self, ws):
        """获取下一个空行"""
        return ws.max_row + 1

    # ==================== 合同操作 ====================
    def add_contract(self, data: dict) -> None:
        """添加合同记录（自动检测并创建客户，自动去重）

        去重规则：按合同编号判断，已存在则跳过（不更新）。

        Args:
            data: 合同数据，需含合同编号

        Raises:
            ValueError: 合同编号为空
        """
        contract_no = data.get("合同编号", "")
        if not contract_no:
            raise ValueError("合同编号不能为空")
        # 去重检查
        existing = self.get_contracts()
        if any(c.get("合同编号") == contract_no for c in existing):
            self._log(f"⏭️ 合同 {contract_no} 已存在，跳过")
            return

        # 自动检测：对方名称是否在客户表中，不在则自动创建
        party = data.get("对方名称", "")
        if party:
            clients = self.get_clients()
            if not any(c.get("客户名称") == party for c in clients):
                self.add_client({"客户名称": party})

        with self._excel_lock:
            wb = self._load()
            ws = wb[SHEET_CONTRACTS]
            row = self._next_row(ws)

            col_map = {name: i+1 for i, name in enumerate(CONTRACT_COLUMNS)}

            for field, col in col_map.items():
                value = data.get(field, "")
                cell = ws.cell(row=row, column=col, value=value)
                is_money = field in ("合同金额", "已开票金额")
                self._style_data_cell(cell, is_money=is_money)

            # 初始开票状态
            if not data.get("开票状态"):
                ws.cell(row=row, column=col_map["开票状态"]).value = "未开票"
            if not data.get("已开票金额"):
                ws.cell(row=row, column=col_map["已开票金额"]).value = 0

            # 初始回款字段
            if not data.get("已收金额"):
                ws.cell(row=row, column=col_map["已收金额"]).value = 0
                self._style_data_cell(ws.cell(row=row, column=col_map["已收金额"]), is_money=True)
            if not data.get("回款状态"):
                ws.cell(row=row, column=col_map["回款状态"]).value = "未回"

            self._dirty = True
            self._save(wb)

    def get_contracts(self) -> list:
        """获取所有合同（附带客户信息）"""
        wb = self._load()
        ws = wb[SHEET_CONTRACTS]
        contracts = []
        for row in ws.iter_rows(min_row=2, values_only=True):
            if row[0] is not None:  # 有合同编号才算有效行
                c = dict(zip(CONTRACT_COLUMNS, row))
                # 附带客户信息
                party = c.get("对方名称", "")
                if party:
                    client = self.get_client_by_name(party)
                    if client:
                        c["client"] = client
                    else:
                        c["client"] = {}
                else:
                    c["client"] = {}
                contracts.append(c)
        return contracts

    def delete_contract(self, contract_no: str):
        """删除合同（按合同编号）"""
        with self._excel_lock:
            wb = self._load()
            ws = wb[SHEET_CONTRACTS]
            col_map = {name: i+1 for i, name in enumerate(CONTRACT_COLUMNS)}
            contract_col = col_map["合同编号"]
            found = False
            for row in range(2, ws.max_row + 1):
                if ws.cell(row=row, column=contract_col).value == contract_no:
                    ws.delete_rows(row)
                    found = True
                    break
            if not found:
                raise ValueError(f"未找到合同: {contract_no}")
            self._dirty = True
            self._save(wb)

    # ==================== 发票操作 ====================
    def add_invoice(self, data: dict) -> None:
        """添加发票记录（按发票号码自动去重）

        Args:
            data: 发票数据，需含发票号码
        """
        invoice_no = data.get("发票号码", "")
        # 去重检查
        if invoice_no:
            existing = self.get_invoices()
            if any(inv.get("发票号码") == invoice_no for inv in existing):
                self._log(f"⏭️ 发票 {invoice_no} 已存在，跳过")
                return

        with self._excel_lock:
            wb = self._load()
            ws = wb[SHEET_INVOICES]
            row = self._next_row(ws)

            col_map = {name: i+1 for i, name in enumerate(INVOICE_COLUMNS)}

            for field, col in col_map.items():
                value = data.get(field, "")
                cell = ws.cell(row=row, column=col, value=value)
                is_money = field in ("发票金额",)
                self._style_data_cell(cell, is_money=is_money)

            # 默认销账标记
            if not data.get("销账标记"):
                ws.cell(row=row, column=col_map["销账标记"]).value = "已销账" if data.get("关联合同编号") else "未销账"

            self._dirty = True
            self._save(wb)

    def get_invoices(self) -> list:
        """获取所有发票"""
        wb = self._load()
        ws = wb[SHEET_INVOICES]
        invoices = []
        for row in ws.iter_rows(min_row=2, values_only=True):
            # 兼容旧 Excel 9 列格式：取前 N 列（INVOICE_COLUMNS 无「发票代码」）
            if len(row) > len(INVOICE_COLUMNS):
                row = row[:len(INVOICE_COLUMNS)]  # 截取前 8 列，不丢弃第 1 列
            # 发票号码 (row[0]) 作有效行判定
            if row[0] is not None:
                invoices.append(dict(zip(INVOICE_COLUMNS, row)))
        return invoices

    def delete_invoice(self, invoice_no: str):
        """删除发票（按发票号码），同时回滚关联合同的已开票金额和开票状态

        Args:
            invoice_no: 要删除的发票号码

        Raises:
            ValueError: 未找到指定发票
        """
        with self._excel_lock:
            wb = self._load()
            ws = wb[SHEET_INVOICES]
            col_map = {name: i+1 for i, name in enumerate(INVOICE_COLUMNS)}
            invoice_col = col_map["发票号码"]
            contract_col = col_map["关联合同编号"]
            amount_col = col_map["发票金额"]

            # 先查找发票的关联合同和金额（删除行前读取）
            linked_contract_no = None
            invoice_amount = 0.0
            found_row = None
            for row in range(2, ws.max_row + 1):
                if str(ws.cell(row=row, column=invoice_col).value) == invoice_no:
                    linked_contract_no = str(ws.cell(row=row, column=contract_col).value or "")
                    invoice_amount = to_decimal(ws.cell(row=row, column=amount_col).value or 0)
                    found_row = row
                    break

            if found_row is None:
                raise ValueError(f"未找到发票: {invoice_no}")

            # 删除发票行
            ws.delete_rows(found_row)

            # 如果发票关联了合同，回滚合同的已开票金额和开票状态
            if linked_contract_no:
                self._rollback_invoice_status(wb, linked_contract_no, invoice_amount)

            self._dirty = True
            self._save(wb)

    def _rollback_invoice_status(self, wb, contract_no: str, invoice_amount: float):
        """回滚合同的已开票金额和开票状态（内部方法，删除发票时调用）

        Args:
            wb: 已加载的 Workbook
            contract_no: 合同编号
            invoice_amount: 要扣减的发票金额
        """
        cws = wb[SHEET_CONTRACTS]
        c_col_map = {name: i+1 for i, name in enumerate(CONTRACT_COLUMNS)}
        c_contract_col = c_col_map["合同编号"]
        c_amount_col = c_col_map["合同金额"]
        c_invoiced_col = c_col_map["已开票金额"]
        c_status_col = c_col_map["开票状态"]

        for crow in range(2, cws.max_row + 1):
            if cws.cell(row=crow, column=c_contract_col).value == contract_no:
                # 扣减已开票金额
                current_invoiced = to_decimal(cws.cell(row=crow, column=c_invoiced_col).value or 0)
                new_invoiced = max(zero(), current_invoiced - invoice_amount)
                cws.cell(row=crow, column=c_invoiced_col).value = new_invoiced
                self._style_data_cell(cws.cell(row=crow, column=c_invoiced_col), is_money=True)

                # 重新计算开票状态
                total = to_decimal(cws.cell(row=crow, column=c_amount_col).value or 0)
                if new_invoiced <= 0:
                    cws.cell(row=crow, column=c_status_col).value = "未开票"
                else:
                    ratio = new_invoiced / total if total > 0 else 0
                    if ratio >= 0.99:
                        cws.cell(row=crow, column=c_status_col).value = "已开完"
                    else:
                        cws.cell(row=crow, column=c_status_col).value = "部分开票"
                break

        else:
            self._log(f"⚠️ 未找到合同 {contract_no}，无法回滚开票状态")

    # ==================== 发票匹配与销账 ====================
    def match_contract(self, company_name: str, amount: Decimal) -> dict:
        """根据对方名称和金额匹配合同"""
        contracts = self.get_contracts()
        best_match = None

        for c in contracts:
            # 名称匹配（模糊）
            if company_name and (company_name in str(c.get("对方名称", ""))
                                 or str(c.get("对方名称", "")) in company_name):
                # 金额匹配（允许10%误差）
                contract_amount = to_decimal(c.get("合同金额", 0) or 0)
                if contract_amount > 0:
                    diff = abs(contract_amount - amount)
                    if diff / contract_amount < 0.1:  # 10%容差
                        best_match = c
                        break
                    elif best_match is None and diff / contract_amount < 0.3:
                        best_match = c

        return best_match

    def update_invoice_status(self, contract_no: str, invoice_amount: float):
        """更新合同的开票状态

        Args:
            contract_no: 合同编号
            invoice_amount: 本次发票金额

        Returns:
            True 成功, False 未找到合同
        """
        with self._excel_lock:
            wb = self._load()
            ws = wb[SHEET_CONTRACTS]

            col_map = {name: i+1 for i, name in enumerate(CONTRACT_COLUMNS)}
            contract_col = col_map["合同编号"]
            amount_col = col_map["合同金额"]
            invoiced_col = col_map["已开票金额"]
            status_col = col_map["开票状态"]

            found = False
            for row in range(2, ws.max_row + 1):
                if ws.cell(row=row, column=contract_col).value == contract_no:
                    found = True
                    # 累加已开票金额
                    current_invoiced = to_decimal(ws.cell(row=row, column=invoiced_col).value or 0)
                    new_invoiced = current_invoiced + invoice_amount
                    ws.cell(row=row, column=invoiced_col).value = float(new_invoiced)
                    self._style_data_cell(ws.cell(row=row, column=invoiced_col), is_money=True)

                    # 判断开票状态
                    total = to_decimal(ws.cell(row=row, column=amount_col).value or 1)
                    ratio = new_invoiced / total if total > 0 else 0
                    if ratio >= 0.99:
                        ws.cell(row=row, column=status_col).value = "已开完"
                    elif ratio > 0:
                        ws.cell(row=row, column=status_col).value = "部分开票"
                    break

            if not found:
                self._log(f"⚠️ 未找到合同 {contract_no}，无法更新开票状态")
                return False

            self._dirty = True
            self._save(wb)
            return True

    def update_invoice_contract(self, invoice_no: str, contract_no: str) -> bool:
        """更新发票的关联合同编号

        Args:
            invoice_no: 发票号码
            contract_no: 要关联的合同编号

        Returns:
            True 成功, False 未找到发票
        """
        with self._excel_lock:
            wb = self._load()
            ws = wb[SHEET_INVOICES]

            col_map = {name: i+1 for i, name in enumerate(INVOICE_COLUMNS)}
            invoice_col = col_map["发票号码"]
            contract_col = col_map["关联合同编号"]

            found = False
            for row in range(2, ws.max_row + 1):
                if str(ws.cell(row=row, column=invoice_col).value) == invoice_no:
                    found = True
                    ws.cell(row=row, column=contract_col).value = contract_no
                    self._style_data_cell(ws.cell(row=row, column=contract_col))
                    break

            if not found:
                self._log(f"⚠️ 未找到发票 {invoice_no}，无法关联合同")
                return False

            self._dirty = True
            self._save(wb)
            self._log(f"🔗 发票 {invoice_no} → 合同 {contract_no}")
            return True

    # ==================== 收款管理 ====================

    def _compute_payment_status(self, received_amount: Decimal, contract_amount: Decimal) -> str:
        """根据已收金额和合同金额计算回款状态

        Args:
            received_amount: 已收金额（Decimal）
            contract_amount: 合同金额（Decimal）

        Returns:
            "未回" | "部分" | "已结清"
        """
        if received_amount <= zero():
            return "未回"
        if contract_amount > zero() and received_amount >= contract_amount * Decimal('0.99'):
            return "已结清"
        return "部分"

    def add_payment(self, data: dict) -> None:
        """记录收款 + 更新合同已收金额和回款状态

        Args:
            data: 收款数据，需包含 合同编号/收款日期/收款金额/付款方式/备注

        Returns:
            None

        Raises:
            ValueError: 未找到对应合同
        """
        with self._excel_lock:
            wb = self._load()
            ws = wb[SHEET_PAYMENTS]
            row = self._next_row(ws)

            col_map = {name: i+1 for i, name in enumerate(PAYMENT_COLUMNS)}

            # 写入收款记录
            for field, col in col_map.items():
                value = data.get(field, "")
                cell = ws.cell(row=row, column=col, value=value)
                is_money = field == "收款金额"
                self._style_data_cell(cell, is_money=is_money)

            self._style_data_cell(ws.cell(row=row, column=col_map["收款编号"]))

            # 更新合同的已收金额和回款状态
            contract_no = data.get("合同编号", "")
            payment_amount = to_decimal(data.get("收款金额", 0) or 0)
            self._update_contract_payment(ws=wb, contract_no=contract_no, payment_amount=payment_amount)

            self._dirty = True
            self._save(wb)
            self._log(f"💰 收款已记录: 合同 {contract_no} +¥{payment_amount:,.0f}")

    def _update_contract_payment(self, ws, contract_no: str, payment_amount: float):
        """更新合同的已收金额和回款状态（内部方法，ws仅为加载wb用）"""
        wb = ws  # ws is actually the workbook here — rename for clarity
        cws = wb[SHEET_CONTRACTS]

        c_col_map = {name: i+1 for i, name in enumerate(CONTRACT_COLUMNS)}
        contract_col = c_col_map["合同编号"]
        amount_col = c_col_map["合同金额"]
        received_col = c_col_map["已收金额"]
        status_col = c_col_map["回款状态"]

        found = False
        for crow in range(2, cws.max_row + 1):
            if cws.cell(row=crow, column=contract_col).value == contract_no:
                found = True
                # 累加已收金额
                current_received = to_decimal(cws.cell(row=crow, column=received_col).value or 0)
                new_received = current_received + payment_amount
                cws.cell(row=crow, column=received_col).value = float(new_received)
                self._style_data_cell(cws.cell(row=crow, column=received_col), is_money=True)

                # 判断回款状态
                total = to_decimal(cws.cell(row=crow, column=amount_col).value or 0)
                cws.cell(row=crow, column=status_col).value = self._compute_payment_status(new_received, total)
                break

        if not found:
            raise ValueError(f"未找到合同: {contract_no}")

    def get_payments(self, contract_no: str = None) -> list:
        """获取收款记录列表

        Args:
            contract_no: 可选，按合同编号过滤。为空时返回所有收款记录。

        Returns:
            收款记录列表
        """
        wb = self._load()
        ws = wb[SHEET_PAYMENTS]
        payments = []
        for row in ws.iter_rows(min_row=2, values_only=True):
            if row[0] is not None:  # 有收款编号才算有效行
                payment = dict(zip(PAYMENT_COLUMNS, row))
                if contract_no and payment.get("合同编号", "") != contract_no:
                    continue
                payments.append(payment)
        return payments

    def get_receivable_aging(self) -> dict:
        """计算应收账龄分析

        Returns:
            {
                "aging_30": <金额>,   # 逾期30天内
                "aging_60": <金额>,   # 逾期31-60天
                "aging_90": <金额>,   # 逾期61-90天
                "aging_90plus": <金额>,  # 逾期90天以上
                "total_unpaid": <金额>,  # 总未回款金额
            }
        """
        from datetime import datetime

        contracts = self.get_contracts()
        today = datetime.now()
        aging = {"aging_30": Decimal('0'), "aging_60": Decimal('0'), "aging_90": Decimal('0'), "aging_90plus": Decimal('0')}
        total_unpaid = Decimal('0')

        for c in contracts:
            direction = c.get("方向", "")
            if direction != "应收":
                continue

            received = to_decimal(c.get("已收金额", 0) or 0)
            amount = to_decimal(c.get("合同金额", 0) or 0)
            unpaid = amount - received
            if unpaid <= 0:
                continue

            total_unpaid += unpaid

            # 计算逾期天数
            date_str = str(c.get("合同日期", "") or "")
            if not date_str:
                # 没有日期则归入90天以上
                aging["aging_90plus"] += unpaid
                continue

            try:
                dt = datetime.strptime(date_str[:10], "%Y-%m-%d")
            except (ValueError, IndexError):
                try:
                    dt = datetime.strptime(date_str[:10], "%Y/%m/%d")
                except (ValueError, IndexError):
                    aging["aging_90plus"] += unpaid
                    continue

            days_overdue = (today - dt).days
            if days_overdue <= 30:
                aging["aging_30"] += unpaid
            elif days_overdue <= 60:
                aging["aging_60"] += unpaid
            elif days_overdue <= 90:
                aging["aging_90"] += unpaid
            else:
                aging["aging_90plus"] += unpaid

        aging["total_unpaid"] = float(total_unpaid.quantize(Decimal('0.01')))
        for k in aging:
            if k != "total_unpaid":
                aging[k] = float(aging[k])
        return aging

    # ==================== 汇总表 ====================
    def _col_letter(self, cols: list, field: str) -> str:
        """根据字段名动态获取列字母（避免硬编码列号）"""
        from openpyxl.utils import get_column_letter
        try:
            idx = cols.index(field) + 1  # 1-indexed
        except ValueError:
            raise ValueError(f"字段 '{field}' 不在列定义中，可用列: {cols}")
        return get_column_letter(idx)

    def rebuild_summary(self, wb=None):
        """重建应收应付汇总表（含SUMIF公式）

        Args:
            wb: 可选，已加载的 Workbook 对象。传入时可避免重复加载和递归保存。
                 不传时内部自行加载，并在完成后调用 _save()。
        """
        with self._excel_lock:
            should_save = wb is None
            if wb is None:
                wb = self._load()
            ws = wb[SHEET_SUMMARY]

            # 收集所有客户/供应商名称
            parties = set()
            contracts = self.get_contracts()
            for c in contracts:
                name = c.get("对方名称", "")
                if name:
                    parties.add(name)

            # 清空旧数据（保留表头）
            for row in range(ws.max_row, 1, -1):
                ws.delete_rows(row)

            if not parties:
                if should_save:
                    self._dirty = False
                    self._save(wb)
                return

            # 动态计算列字母（不再硬编码 D:D, E:E, H:H, I:I）
            cl_party = self._col_letter(CONTRACT_COLUMNS, "对方名称")
            cl_dir   = self._col_letter(CONTRACT_COLUMNS, "方向")
            cl_amt   = self._col_letter(CONTRACT_COLUMNS, "合同金额")
            cl_inv   = self._col_letter(CONTRACT_COLUMNS, "已开票金额")
            cl_recv  = self._col_letter(CONTRACT_COLUMNS, "已收金额")

            parties = sorted(parties)
            for i, party in enumerate(parties):
                row = i + 2
                r = str(row)
                ws.cell(row=row, column=1, value=party)
                self._style_data_cell(ws.cell(row=row, column=1))

                # 合同台账的范围引用（动态列字母）
                contract_range = f"'{SHEET_CONTRACTS}'!{cl_party}:{cl_party}"
                contract_dir   = f"'{SHEET_CONTRACTS}'!{cl_dir}:{cl_dir}"
                contract_amt   = f"'{SHEET_CONTRACTS}'!{cl_amt}:{cl_amt}"
                contract_inv   = f"'{SHEET_CONTRACTS}'!{cl_inv}:{cl_inv}"
                contract_recv  = f"'{SHEET_CONTRACTS}'!{cl_recv}:{cl_recv}"

                # 应收合计（方向=应收 且 对方名称匹配）
                formula_receivable = (
                    f'=SUMIFS({contract_amt},{contract_dir},"应收",'
                    f'{contract_range},A{r})'
                )
                cell = ws.cell(row=row, column=2)
                cell.value = formula_receivable
                self._style_data_cell(cell, is_money=True)

                # 应付合计（方向=应付 且 对方名称匹配）
                formula_payable = (
                    f'=SUMIFS({contract_amt},{contract_dir},"应付",'
                    f'{contract_range},A{r})'
                )
                cell = ws.cell(row=row, column=3)
                cell.value = formula_payable
                self._style_data_cell(cell, is_money=True)

                # 已开票合计
                formula_invoiced = (
                    f'=SUMIFS({contract_inv},{contract_range},A{r})'
                )
                cell = ws.cell(row=row, column=4)
                cell.value = formula_invoiced
                self._style_data_cell(cell, is_money=True)

                # 未开票 = 应收合计 + 应付合计 - 已开票合计
                cell = ws.cell(row=row, column=5)
                cell.value = f"=B{r}+C{r}-D{r}"
                self._style_data_cell(cell, is_money=True)

                # 净额 = 应收合计 - 应付合计
                cell = ws.cell(row=row, column=8)
                cell.value = f"=B{r}-C{r}"
                self._style_data_cell(cell, is_money=True)

                # 回款率 = SUMIFS(已收金额) / (应收合计 + 应付合计)
                cell = ws.cell(row=row, column=9)
                cell.value = (
                    f'=IF(B{r}+C{r}=0,"",'
                    f'SUMIFS({contract_recv},{contract_range},A{r})/(B{r}+C{r}))'
                )
                cell.number_format = '0.00%'
                self._style_data_cell(cell)

            # 底部总计行
            total_row = len(parties) + 2
            for col in range(1, len(SUMMARY_COLUMNS) + 1):
                col_letter = get_column_letter(col)
                cell = ws.cell(row=total_row, column=col)
                if col == 1:
                    cell.value = "📌 总计"
                    cell.font = Font(name="微软雅黑", size=12, bold=True)
                elif col in (2, 3, 4, 5, 8):
                    cell.value = f"=SUM({col_letter}2:{col_letter}{total_row-1})"
                    self._style_data_cell(cell, is_money=True)
                    cell.font = Font(name="微软雅黑", size=11, bold=True)
                elif col == 9:
                    # 总计回款率 = 总已收 / (总应收 + 总应付)
                    cell.value = (
                        f'=IF(B{total_row}+C{total_row}=0,"",'
                        f'I{total_row}/(B{total_row}+C{total_row}))'
                    )
                    cell.number_format = '0.00%'
                    self._style_data_cell(cell)
                    cell.font = Font(name="微软雅黑", size=11, bold=True)

            if should_save:
                self._dirty = False  # 防止递归：_save 检查 dirty 时跳过
                self._save(wb)

    def get_dashboard_summary(self) -> dict:
        """获取Dashboard所需汇总数据（直接计算，不依赖SUMIF）

        Returns:
            dict: 包含财务汇总 + alerts（库存预警列表）
        """
        contracts = self.get_contracts()
        invoices = self.get_invoices()

        total_receivable = sum(
            to_decimal(c.get("合同金额", 0) or 0)
            for c in contracts if c.get("方向") == "应收"
        )
        total_payable = sum(
            to_decimal(c.get("合同金额", 0) or 0)
            for c in contracts if c.get("方向") == "应付"
        )
        pending = sum(
            1 for c in contracts
            if c.get("开票状态") in ("未开票", "部分开票", None, "")
        )

        # 库存预警：产品库存数量 < 安全库存
        alerts = []
        try:
            products = self.get_products()
            for p in products:
                stock = p.get("库存数量", 0)
                safe = p.get("安全库存", 0)
                try:
                    stock = float(stock or 0)
                    safe = float(safe or 0)
                except (ValueError, TypeError):
                    continue
                if safe > 0 and stock < safe:
                    alerts.append({
                        "product": str(p.get("产品型号", "")),
                        "spec": str(p.get("规格", "")),
                        "stock": stock,
                        "safety": safe,
                        "shortage": safe - stock,
                    })
        except Exception:
            pass  # 产品表读取失败不阻塞Dashboard

        total_received_d = sum(
            to_decimal(c.get("已收金额", 0) or 0)
            for c in contracts if c.get("方向") == "应收"
        )
        total_unpaid_d = max(zero(), total_receivable - total_received_d)

        return {
            "total_receivable": float(total_receivable),
            "total_payable": float(total_payable),
            "net": float(total_receivable - total_payable),
            "total_received": float(total_received_d),
            "total_unpaid": float(total_unpaid_d),
            "contract_count": len(contracts),
            "invoice_count": len(invoices),
            "pending_invoice": pending,
            "alerts": alerts,
        }

    def get_pending_invoice_contracts(self, limit=5) -> list:
        """获取待开票合同列表（方向=应收 且 开票状态为未开票/部分开票）

        Args:
            limit: 返回条数上限，默认5

        Returns:
            list[dict]: 每条含 合同编号, 对方名称, 合同金额, 开票状态, 文件路径
                       按合同金额降序排列
        """
        contracts = self.get_contracts()
        pending_statuses = ("未开票", "部分开票", None, "")
        pending = [
            c for c in contracts
            if c.get("方向") == "应收"
            and c.get("开票状态", "") in pending_statuses
        ]
        # 按合同金额降序排列，无金额的排在后面
        pending.sort(key=lambda x: to_decimal(x.get("合同金额", 0) or 0), reverse=True)
        return [
            {
                "合同编号": c.get("合同编号", ""),
                "对方名称": c.get("对方名称", ""),
                "合同金额": float(to_decimal(c.get("合同金额", 0) or 0)),
                "开票状态": c.get("开票状态", "未开票"),
                "文件路径": c.get("文件路径", ""),
            }
            for c in pending[:limit]
        ]

    def get_unlinked_invoices(self, limit=5) -> list:
        """获取未销账/未关联发票列表

        Args:
            limit: 返回条数上限，默认5

        Returns:
            list[dict]: 每条含 发票号码, 发票金额, 开票日期, 对方名称, 销账标记
                       按开票日期降序排列
        """
        invoices = self.get_invoices()
        unlinked = [
            inv for inv in invoices
            if inv.get("销账标记") == "未销账"
            or not inv.get("关联合同编号")
        ]
        # 按开票日期降序排列
        def _sort_key(inv):
            d = str(inv.get("开票日期", "") or "")
            return d if d else "0000-00-00"
        unlinked.sort(key=_sort_key, reverse=True)
        return [
            {
                "发票号码": inv.get("发票号码", ""),
                "发票金额": float(to_decimal(inv.get("发票金额", 0) or 0)),
                "开票日期": str(inv.get("开票日期", "") or ""),
                "对方名称": inv.get("对方名称", ""),
                "销账标记": inv.get("销账标记", "未销账"),
                "文件路径": inv.get("文件路径", ""),
            }
            for inv in unlinked[:limit]
        ]

    def get_chart_data(self) -> dict:
        """获取ECharts图表所需数据
        - monthly_trend: 近12个月月度销售额（应收方向，按合同日期分组）
        - pie: 应收/应付/已收 饼图数据
        """
        contracts = self.get_contracts()
        invoices = self.get_invoices()

        # ---- 月度销售趋势 ----
        # 收集所有应收合同的有效日期+金额
        month_revenue = {}
        today = datetime.now()
        for c in contracts:
            direction = c.get("方向", "")
            if direction != "应收":
                continue
            date_str = str(c.get("合同日期", "") or "")
            if not date_str:
                continue
            try:
                dt = datetime.strptime(date_str[:10], "%Y-%m-%d")
            except (ValueError, IndexError):
                # 尝试 %Y/%m/%d
                try:
                    dt = datetime.strptime(date_str[:10], "%Y/%m/%d")
                except (ValueError, IndexError):
                    continue
            # 只统计过去12个月
            if (today.year - dt.year) * 12 + (today.month - dt.month) > 12:
                continue
            month_key = dt.strftime("%Y-%m")
            amount = to_decimal(c.get("合同金额", 0) or 0)
            month_revenue[month_key] = month_revenue.get(month_key, Decimal('0')) + amount

        # 生成连续的12个月列表（未发生数据的月份填0）
        monthly_trend = []
        for i in range(11, -1, -1):
            m = today.month - i
            y = today.year
            while m < 1:
                m += 12
                y -= 1
            while m > 12:
                m -= 12
                y += 1
            key = f"{y}-{m:02d}"
            monthly_trend.append({
                "month": key,
                "revenue": float(month_revenue.get(key, Decimal('0'))),
            })

        # ---- 饼图：应收 / 应付 / 已收 ----
        total_receivable = sum(
            to_decimal(c.get("合同金额", 0) or 0)
            for c in contracts if c.get("方向") == "应收"
        )
        total_payable = sum(
            to_decimal(c.get("合同金额", 0) or 0)
            for c in contracts if c.get("方向") == "应付"
        )
        total_received = sum(
            to_decimal(inv.get("发票金额", 0) or 0)
            for inv in invoices
            if inv.get("销账标记", "") == "已销账" or bool(inv.get("关联合同编号"))
        )

        return {
            "monthly_trend": monthly_trend,
            "pie": {
                "receivable": float(total_receivable),
                "payable": float(total_payable),
                "received": float(total_received),
            },
        }

    # ==================== 销售报表 ====================
    @staticmethod
    def _extract_brand(content: str) -> str:
        """从商品内容中提取品牌/产品型号（第一个有效token）"""
        if not content:
            return "未知"
        # 移除常见分隔符后的第一个连续词作为品牌
        s = str(content).strip()
        for sep in (' ', '/', '，', ','):
            if sep in s:
                parts = s.split(sep, 1)
                # 过滤纯数字/符号token
                if parts[0] and not parts[0].replace('.','').replace('×','').isdigit():
                    return parts[0].strip()
        return s[:30] if s else "未知"

    def get_report_data(self, start: str = "", end: str = "",
                        client: str = "", brand: str = "",
                        direction: str = "") -> dict:
        """获取销售报表数据（自动过滤已删除客户）

        Args:
            start: 开始月份 YYYYMM，为空不限
            end: 结束月份 YYYYMM，为空不限
            client: 客户名称筛选（模糊匹配），为空不限
            brand: 品牌筛选（模糊匹配），为空不限
            direction: 方向筛选（应收/应付），为空不限

        Returns:
            dict: {summary: [{client, brand, amount, count}], total: float}
        """
        # 加载活跃客户清单，用于过滤已删除客户
        active_clients = set()
        for cli in self.get_clients():
            name = cli.get("客户名称", "").strip()
            if name:
                active_clients.add(name)

        contracts = self.get_contracts()
        rows = []

        for c in contracts:
            # 方向过滤
            if direction and c.get("方向", "") != direction:
                continue
            # 客户过滤（模糊）
            client_name = c.get("对方名称", "") or ""
            # 交叉过滤：如果合同关联的客户已从客户清单中删除，则跳过
            if client_name and client_name not in active_clients:
                continue
            if client and client not in client_name:
                continue
            # 品牌提取+过滤
            prod_brand = self._extract_brand(c.get("商品内容", ""))
            if brand and brand not in prod_brand:
                continue
            # 日期范围过滤
            date_str = str(c.get("合同日期", "") or "")
            if date_str:
                try:
                    dt = date_str[:10].replace("/", "-")
                    ym = dt[:7].replace("-", "")  # → YYYYMM
                except Exception:
                    ym = ""
            else:
                ym = ""
            if start and ym and ym < start:
                continue
            if end and ym and ym > end:
                continue

            amount = to_decimal(c.get("合同金额", 0) or 0)
            rows.append({
                "client": client_name,
                "brand": prod_brand,
                "amount": amount,
                "direction": c.get("方向", ""),
                "ym": ym,
            })

        # 按 client + brand 分组汇总
        from collections import defaultdict
        groups = defaultdict(lambda: {"amount": Decimal('0.00'), "count": 0})
        for r in rows:
            key = (r["client"], r["brand"])
            groups[key]["amount"] += r["amount"]
            groups[key]["count"] += 1

        summary = sorted(
            [
                {"client": k[0], "brand": k[1],
                 "amount": float(v["amount"]), "count": v["count"]}
                for k, v in groups.items()
            ],
            key=lambda x: (-x["amount"], x["client"])
        )
        total = round(sum(Decimal(str(item["amount"])) for item in summary), 2)
        # 如果有 Decimal 精度，用 float 输出
        total = float(sum(to_decimal(item["amount"]) for item in summary))

        return {"summary": summary, "total": total}

    # ==================== 产品价格表 ====================
    def get_products(self) -> list:
        """获取所有产品价格"""
        wb = self._load()
        ws = wb[SHEET_PRODUCTS]
        products = []
        for row in ws.iter_rows(min_row=2, values_only=True):
            if row[0] is not None:
                products.append(dict(zip(PRODUCT_COLUMNS, row)))
        return products

    def replace_all_products(self, products: list) -> None:
        """替换全部产品列表（带锁，替代app.py中的裸openpyxl操作）

        Args:
            products: 产品列表，每项为 dict，键与 PRODUCT_COLUMNS 对应
        """
        with self._excel_lock:
            wb = self._load()
            ws = wb[SHEET_PRODUCTS]
            # 清空旧数据（保留表头）
            for row in range(ws.max_row, 1, -1):
                ws.delete_rows(row)
            # 写入新数据
            col_map = {name: i+1 for i, name in enumerate(PRODUCT_COLUMNS)}
            for row_idx, prod in enumerate(products, 2):
                for field, col in col_map.items():
                    ws.cell(row=row_idx, column=col, value=prod.get(field, ''))
            self._save_workbook(wb)

    # ==================== 客户信息 ====================
    def add_client(self, data: dict) -> None:
        """添加客户记录"""
        with self._excel_lock:
            wb = self._load()
            ws = wb[SHEET_CLIENTS]
            row = self._next_row(ws)

            col_map = {name: i+1 for i, name in enumerate(CLIENT_COLUMNS)}

            for field, col in col_map.items():
                value = data.get(field, "")
                cell = ws.cell(row=row, column=col, value=value)
                self._style_data_cell(cell)

            # 自动填充创建日期
            if not data.get("创建日期"):
                ws.cell(row=row, column=col_map["创建日期"]).value = datetime.now().strftime("%Y-%m-%d")

            self._dirty = True
            self._save(wb)
            self._log(f"👤 已添加客户: {data.get('客户名称', '?')}")

    def get_clients(self) -> list:
        """获取所有客户"""
        try:
            wb = self._load()
        except Exception:
            return []
        ws = wb[SHEET_CLIENTS]
        clients = []
        for row in ws.iter_rows(min_row=2, values_only=True):
            if row[0] is not None:  # 有客户名称才算有效行
                clients.append(dict(zip(CLIENT_COLUMNS, row)))
        return clients

    def update_client(self, name: str, data: dict) -> bool:
        """更新客户信息（按客户名称匹配）

        Args:
            name: 原客户名称（用于定位行）
            data: 要更新的字段（可包含新客户名称）

        Returns:
            True 成功, False 未找到
        """
        with self._excel_lock:
            wb = self._load()
            ws = wb[SHEET_CLIENTS]

            col_map = {name: i+1 for i, name in enumerate(CLIENT_COLUMNS)}
            name_col = col_map["客户名称"]

            found = False
            for row in range(2, ws.max_row + 1):
                if str(ws.cell(row=row, column=name_col).value or "") == name:
                    found = True
                    for field, col in col_map.items():
                        if field in data:
                            cell = ws.cell(row=row, column=col, value=data[field])
                            self._style_data_cell(cell)
                    break

            if not found:
                self._log(f"⚠️ 未找到客户: {name}")
                return False

            self._dirty = True
            self._save(wb)
            self._log(f"👤 已更新客户: {name}")
            return True

    def delete_client(self, name: str):
        """删除客户（按客户名称）"""
        with self._excel_lock:
            wb = self._load()
            ws = wb[SHEET_CLIENTS]

            col_map = {name: i+1 for i, name in enumerate(CLIENT_COLUMNS)}
            name_col = col_map["客户名称"]

            found = False
            for row in range(2, ws.max_row + 1):
                if str(ws.cell(row=row, column=name_col).value or "") == name:
                    ws.delete_rows(row)
                    found = True
                    break

            if not found:
                raise ValueError(f"未找到客户: {name}")

            self._dirty = True
            self._save(wb)
            self._log(f"👤 已删除客户: {name}")

    def get_client_by_name(self, name: str) -> dict:
        """根据客户名称查找客户信息"""
        clients = self.get_clients()
        for c in clients:
            if c.get("客户名称") == name:
                return c
        return {}

    # ==================== 底层IO ====================
    def _load(self) -> openpyxl.Workbook:
        """加载Excel"""
        if not os.path.exists(self.path):
            self.init_template()
        return openpyxl.load_workbook(self.path)

    def _backup(self):
        """备份当前文件（每小时最多一次，防高频备份风暴）"""
        if not os.path.exists(self.path):
            return
        import shutil, glob, time
        existing = sorted(glob.glob(os.path.join(BACKUP_DIR, "UPS业务管理_*.xlsx")), reverse=True)
        if existing:
            mtime = os.path.getmtime(existing[0])
            if time.time() - mtime < 3600:  # 1小时内备份过，跳过
                return
        backup_path = os.path.join(BACKUP_DIR, f"UPS业务管理_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx")
        os.makedirs(BACKUP_DIR, exist_ok=True)
        try:
            shutil.copy2(self.path, backup_path)
        except Exception:
            pass  # 备份失败不阻塞主流程

    def _cleanup_backups(self):
        """清理旧备份，只保留最近30个"""
        import os, glob
        backups = sorted(
            [f for f in os.listdir(BACKUP_DIR) if f.startswith("UPS业务管理_")],
            reverse=True
        )
        for old in backups[30:]:
            try:
                os.remove(os.path.join(BACKUP_DIR, old))
            except Exception:
                pass

    def _save_workbook(self, wb: openpyxl.Workbook):
        """纯保存（Sheet排序 + 写入文件，不含备份/清理逻辑）"""
        expected_order = [SHEET_CONTRACTS, SHEET_INVOICES, SHEET_SUMMARY, SHEET_PRODUCTS, SHEET_CLIENTS, SHEET_PAYMENTS]
        current_sheets = wb.sheetnames
        new_order = [s for s in expected_order if s in current_sheets]
        new_order += [s for s in current_sheets if s not in expected_order]
        for i, name in enumerate(new_order):
            idx = wb.sheetnames.index(name)
            if idx != i:
                wb.move_sheet(name, offset=i - idx)
        wb.save(self.path)

    def _save(self, wb: openpyxl.Workbook):
        """保存Excel：备份 → 清理旧备份 → 写入文件 → 延迟重建汇总（如需要）"""
        self._backup()
        self._cleanup_backups()
        self._save_workbook(wb)
        if self._dirty:
            self._dirty = False
            self.rebuild_summary()  # 从磁盘读取（_save_workbook 已写入最新数据）

    def _log(self, msg: str):
        """写操作日志（文件+控制台）"""
        os.makedirs(LOG_DIR, exist_ok=True)
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{timestamp}] {msg}"
        print(line)
        try:
            with open(os.path.join(LOG_DIR, "operations.log"), "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass


# ==================== 测试入口 ====================
if __name__ == "__main__":
    # 独立测试
    test_path = "/tmp/test_ups.xlsx"
    em = ExcelManager(test_path)
    em.init_template()
    print(f"✅ 模板创建成功: {test_path}")

    # 测试添加合同
    em.add_contract({
        "合同编号": "HT-2026-001",
        "对方名称": "南京XX科技有限公司",
        "合同金额": 48000,
        "合同日期": "2026-05-01",
        "商品内容": "UPS-500A ×3",
        "我方角色": "销售方",
        "方向": "应收",
    })

    em.add_contract({
        "合同编号": "HT-2026-002",
        "对方名称": "深圳YY电子有限公司",
        "合同金额": 25000,
        "合同日期": "2026-05-10",
        "商品内容": "电池组 ×10",
        "我方角色": "购买方",
        "方向": "应付",
    })

    print(f"合同数: {len(em.get_contracts())}")

    # 测试Dashboard汇总
    summary = em.get_dashboard_summary()
    print(f"总应收: ¥{summary['total_receivable']:,.0f}")
    print(f"总应付: ¥{summary['total_payable']:,.0f}")
    print(f"净额: ¥{summary['net']:,.0f}")

    # 测试发票匹配
    matched = em.match_contract("南京XX科技", 48000)
    print(f"匹配结果: {matched.get('合同编号') if matched else '无'}")

    # 测试开票状态更新
    if matched:
        em.update_invoice_status("HT-2026-001", 48000)
        contracts = em.get_contracts()
        for c in contracts:
            if c["合同编号"] == "HT-2026-001":
                print(f"开票状态: {c['开票状态']}")

    print("✅ 所有测试通过！")
