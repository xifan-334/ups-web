#!/usr/bin/env python3
"""
UPS销售管理系统 - SQLite 数据层

将存储引擎从 openpyxl/Excel 迁移至 SQLite，保持对外 API 不变。
启动时自动检测 ups.db 是否存在，不存在则从 Excel 迁移。

六大表：
  contracts, invoices, products, clients, payments

与 ExcelManager 保持相同的方法签名：
  get_contracts(), add_contract(), delete_contract()
  get_invoices(), add_invoice(), delete_invoice()
  get_products(), replace_all_products()
  get_clients(), add_client(), update_client(), delete_client(), get_client_by_name()
  get_payments(), add_payment()
  match_contract(), update_invoice_status(), update_invoice_contract()
  get_dashboard_summary(), get_chart_data(), get_report_data()
  get_receivable_aging(), get_pending_invoice_contracts(), get_unlinked_invoices()
"""

import os
import sqlite3
import threading
import shutil
import glob
import time
from datetime import datetime
from decimal import Decimal
from collections import defaultdict

from config import *
from money_utils import to_decimal, to_float, zero

# ==================== 数据库路径 ====================
DB_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(DB_DIR, "ups.db")


def get_db_path():
    """获取数据库文件路径（可被测试覆盖）"""
    return DB_PATH


class DatabaseManager:
    """SQLite 数据管理器 — 与 ExcelManager 保持相同对外 API"""

    def __init__(self, db_path=None):
        self.db_path = db_path or get_db_path()
        self._log(f"📦 数据库: {self.db_path}")
        self._ensure_schema()
        self._auto_migrate()

    # ==================== 线程锁 ====================
    _db_lock = threading.RLock()

    # ==================== 数据库连接 ====================
    def _connect(self):
        """获取数据库连接（每次独立，支持多线程）"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")  # 写前日志，提高并发
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    # ==================== 建表 ====================
    def _ensure_schema(self):
        """创建所有表（如不存在）"""
        with self._db_lock:
            conn = self._connect()
            try:
                conn.executescript("""
                    CREATE TABLE IF NOT EXISTS contracts (
                        contract_no     TEXT PRIMARY KEY,
                        file_path       TEXT DEFAULT '',
                        my_role         TEXT DEFAULT '',
                        party           TEXT DEFAULT '',
                        amount          REAL DEFAULT 0,
                        date            TEXT DEFAULT '',
                        content         TEXT DEFAULT '',
                        direction       TEXT DEFAULT '',
                        invoiced_amount REAL DEFAULT 0,
                        invoice_status  TEXT DEFAULT '未开票',
                        remark              TEXT DEFAULT '',
                        received_amount     REAL DEFAULT 0,
                        payment_status      TEXT DEFAULT '未回',
                        delivery_address    TEXT DEFAULT '',
                        created_at          TEXT DEFAULT (datetime('now','localtime')),
                        updated_at          TEXT DEFAULT (datetime('now','localtime'))
                    );

                    CREATE TABLE IF NOT EXISTS invoices (
                        invoice_no      TEXT PRIMARY KEY,
                        date            TEXT DEFAULT '',
                        contract_no     TEXT DEFAULT '',
                        amount          REAL DEFAULT 0,
                        my_role         TEXT DEFAULT '',
                        party           TEXT DEFAULT '',
                        write_off       TEXT DEFAULT '未销账',
                        file_path       TEXT DEFAULT '',
                        created_at      TEXT DEFAULT (datetime('now','localtime'))
                    );

                    CREATE TABLE IF NOT EXISTS products (
                        id              INTEGER PRIMARY KEY AUTOINCREMENT,
                        model           TEXT DEFAULT '',
                        spec            TEXT DEFAULT '',
                        unit_price      REAL DEFAULT 0,
                        power           REAL DEFAULT 0,
                        stock           REAL DEFAULT 0,
                        safety_stock    REAL DEFAULT 0,
                        remark          TEXT DEFAULT '',
                        category        TEXT DEFAULT ''
                    );

                    CREATE TABLE IF NOT EXISTS clients (
                        id              INTEGER PRIMARY KEY AUTOINCREMENT,
                        name            TEXT UNIQUE DEFAULT '',
                        contact         TEXT DEFAULT '',
                        phone           TEXT DEFAULT '',
                        email           TEXT DEFAULT '',
                        address         TEXT DEFAULT '',
                        remark          TEXT DEFAULT '',
                        created_date    TEXT DEFAULT ''
                    );

                    CREATE TABLE IF NOT EXISTS payments (
                        id              INTEGER PRIMARY KEY AUTOINCREMENT,
                        payment_no      TEXT UNIQUE DEFAULT '',
                        contract_no     TEXT DEFAULT '',
                        date            TEXT DEFAULT '',
                        amount          REAL DEFAULT 0,
                        method          TEXT DEFAULT '',
                        remark          TEXT DEFAULT '',
                        created_at      TEXT DEFAULT (datetime('now','localtime'))
                    );

                    CREATE INDEX IF NOT EXISTS idx_invoices_contract ON invoices(contract_no);
                    CREATE INDEX IF NOT EXISTS idx_payments_contract ON payments(contract_no);
                    CREATE INDEX IF NOT EXISTS idx_contracts_direction ON contracts(direction);
                """)
                conn.commit()

                # 迁移：为旧数据库添加 delivery_address 列
                col_info = conn.execute(
                    "PRAGMA table_info(contracts)"
                ).fetchall()
                col_names = [r["name"] for r in col_info]
                if "delivery_address" not in col_names:
                    conn.execute(
                        "ALTER TABLE contracts ADD COLUMN delivery_address TEXT DEFAULT ''"
                    )
                    conn.commit()
                # 迁移：添加 paid_amount 列（已付金额）
                if "paid_amount" not in col_names:
                    conn.execute(
                        "ALTER TABLE contracts ADD COLUMN paid_amount REAL DEFAULT 0"
                    )
                    conn.commit()
            finally:
                conn.close()

    # ==================== 自动迁移 ====================
    def _auto_migrate(self):
        """自动检测 ups.db 是否有数据，无则从 Excel 迁移（仅首次）"""
        conn = self._connect()
        try:
            count = conn.execute("SELECT COUNT(*) FROM contracts").fetchone()[0]
            if count > 0:
                return  # 已有数据，不再迁移
        finally:
            conn.close()

        excel_path = EXCEL_PATH
        if os.path.exists(excel_path):
            self._log(f"🔄 首次启动：从 Excel 迁移数据...")
            self.migrate_from_excel(excel_path)
            self._log(f"✅ 迁移完成，后续不再从 Excel 读取")
        else:
            self._log(f"ℹ️ 无 Excel 文件，使用空数据库")

    def migrate_from_excel(self, excel_path=None):
        """从 Excel 文件迁移所有数据至 SQLite

        Args:
            excel_path: Excel 文件路径，默认从 config.EXCEL_PATH 读取
        """
        import openpyxl

        excel_path = excel_path or EXCEL_PATH
        if not os.path.exists(excel_path):
            self._log(f"⚠️ Excel 文件不存在: {excel_path}")
            return

        wb = openpyxl.load_workbook(excel_path, data_only=True)
        sheet_names = [s for s in wb.sheetnames]
        self._log(f"📂 打开 Excel: {sheet_names}")

        with self._db_lock:
            conn = self._connect()
            try:
                # ---- 迁移合同 ----
                if SHEET_CONTRACTS in sheet_names:
                    ws = wb[SHEET_CONTRACTS]
                    headers = [ws.cell(row=1, column=c).value for c in range(1, ws.max_column + 1)]
                    col_map = {}
                    for i, h in enumerate(CONTRACT_COLUMNS, 1):
                        if h in headers:
                            col_map[h] = headers.index(h) + 1
                    count = 0
                    for row in range(2, ws.max_row + 1):
                        no = ws.cell(row=row, column=col_map.get("合同编号", 1)).value
                        if no is None:
                            continue
                        try:
                            conn.execute("""
                                INSERT OR IGNORE INTO contracts
                                (contract_no, file_path, my_role, party, amount, date, content,
                                 direction, invoiced_amount, invoice_status, remark,
                                 received_amount, payment_status)
                                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                            """, (
                                str(no or ""),
                                str(ws.cell(row=row, column=col_map.get("文件路径", 2)).value or ""),
                                str(ws.cell(row=row, column=col_map.get("我方角色", 3)).value or ""),
                                str(ws.cell(row=row, column=col_map.get("对方名称", 4)).value or ""),
                                to_float(ws.cell(row=row, column=col_map.get("合同金额", 5)).value or 0),
                                str(ws.cell(row=row, column=col_map.get("合同日期", 6)).value or ""),
                                str(ws.cell(row=row, column=col_map.get("商品内容", 7)).value or ""),
                                str(ws.cell(row=row, column=col_map.get("方向", 8)).value or ""),
                                to_float(ws.cell(row=row, column=col_map.get("已开票金额", 9)).value or 0),
                                str(ws.cell(row=row, column=col_map.get("开票状态", 10)).value or "未开票"),
                                str(ws.cell(row=row, column=col_map.get("备注", 11)).value or ""),
                                to_float(ws.cell(row=row, column=col_map.get("已收金额", 12)).value or 0),
                                str(ws.cell(row=row, column=col_map.get("回款状态", 13)).value or "未回"),
                            ))
                            count += 1
                        except Exception as e:
                            self._log(f"⚠️ 合同迁移跳过 [{no}]: {e}")
                    self._log(f"✅ 迁移合同: {count} 条")

                # ---- 迁移发票 ----
                if SHEET_INVOICES in sheet_names:
                    ws = wb[SHEET_INVOICES]
                    headers = [ws.cell(row=1, column=c).value for c in range(1, ws.max_column + 1)]
                    col_map = {}
                    for i, h in enumerate(INVOICE_COLUMNS, 1):
                        if h in headers:
                            col_map[h] = headers.index(h) + 1
                    count = 0
                    for row in range(2, ws.max_row + 1):
                        no = ws.cell(row=row, column=col_map.get("发票号码", 1)).value
                        if no is None:
                            continue
                        try:
                            conn.execute("""
                                INSERT OR IGNORE INTO invoices
                                (invoice_no, date, contract_no, amount, my_role, party,
                                 write_off, file_path)
                                VALUES (?,?,?,?,?,?,?,?)
                            """, (
                                str(no or ""),
                                str(ws.cell(row=row, column=col_map.get("开票日期", 2)).value or ""),
                                str(ws.cell(row=row, column=col_map.get("关联合同编号", 3)).value or ""),
                                to_float(ws.cell(row=row, column=col_map.get("发票金额", 4)).value or 0),
                                str(ws.cell(row=row, column=col_map.get("我方角色", 5)).value or ""),
                                str(ws.cell(row=row, column=col_map.get("对方名称", 6)).value or ""),
                                str(ws.cell(row=row, column=col_map.get("销账标记", 7)).value or "未销账"),
                                str(ws.cell(row=row, column=col_map.get("文件路径", 8)).value or ""),
                            ))
                            count += 1
                        except Exception as e:
                            self._log(f"⚠️ 发票迁移跳过 [{no}]: {e}")
                    self._log(f"✅ 迁移发票: {count} 条")

                # ---- 迁移产品 ----
                if SHEET_PRODUCTS in sheet_names:
                    ws = wb[SHEET_PRODUCTS]
                    headers = [ws.cell(row=1, column=c).value for c in range(1, ws.max_column + 1)]
                    col_map = {}
                    for i, h in enumerate(PRODUCT_COLUMNS, 1):
                        if h in headers:
                            col_map[h] = headers.index(h) + 1
                    count = 0
                    for row in range(2, ws.max_row + 1):
                        model = ws.cell(row=row, column=col_map.get("产品型号", 1)).value
                        if model is None:
                            continue
                        try:
                            conn.execute("""
                                INSERT INTO products
                                (model, spec, unit_price, power, stock, safety_stock, remark, category)
                                VALUES (?,?,?,?,?,?,?,?)
                            """, (
                                str(model or ""),
                                str(ws.cell(row=row, column=col_map.get("规格", 2)).value or ""),
                                to_float(ws.cell(row=row, column=col_map.get("单价", 3)).value or 0),
                                to_float(ws.cell(row=row, column=col_map.get("功率(W)", 4)).value or 0),
                                to_float(ws.cell(row=row, column=col_map.get("库存数量", 5)).value or 0),
                                to_float(ws.cell(row=row, column=col_map.get("安全库存", 6)).value or 0),
                                str(ws.cell(row=row, column=col_map.get("备注", 7)).value or ""),
                                str(ws.cell(row=row, column=col_map.get("类别", 8)).value or ""),
                            ))
                            count += 1
                        except Exception as e:
                            self._log(f"⚠️ 产品迁移跳过 [{model}]: {e}")
                    self._log(f"✅ 迁移产品: {count} 条")

                # ---- 迁移客户 ----
                if SHEET_CLIENTS in sheet_names:
                    ws = wb[SHEET_CLIENTS]
                    headers = [ws.cell(row=1, column=c).value for c in range(1, ws.max_column + 1)]
                    col_map = {}
                    for i, h in enumerate(CLIENT_COLUMNS, 1):
                        if h in headers:
                            col_map[h] = headers.index(h) + 1
                    count = 0
                    for row in range(2, ws.max_row + 1):
                        name = ws.cell(row=row, column=col_map.get("客户名称", 1)).value
                        if name is None:
                            continue
                        try:
                            conn.execute("""
                                INSERT OR IGNORE INTO clients
                                (name, contact, phone, email, address, remark, created_date)
                                VALUES (?,?,?,?,?,?,?)
                            """, (
                                str(name or ""),
                                str(ws.cell(row=row, column=col_map.get("联系人", 2)).value or ""),
                                str(ws.cell(row=row, column=col_map.get("电话", 3)).value or ""),
                                str(ws.cell(row=row, column=col_map.get("邮箱", 4)).value or ""),
                                str(ws.cell(row=row, column=col_map.get("地址", 5)).value or ""),
                                str(ws.cell(row=row, column=col_map.get("备注", 6)).value or ""),
                                str(ws.cell(row=row, column=col_map.get("创建日期", 7)).value or ""),
                            ))
                            count += 1
                        except Exception as e:
                            self._log(f"⚠️ 客户迁移跳过 [{name}]: {e}")
                    self._log(f"✅ 迁移客户: {count} 条")

                # ---- 迁移收款 ----
                if SHEET_PAYMENTS in sheet_names:
                    ws = wb[SHEET_PAYMENTS]
                    headers = [ws.cell(row=1, column=c).value for c in range(1, ws.max_column + 1)]
                    col_map = {}
                    for i, h in enumerate(PAYMENT_COLUMNS, 1):
                        if h in headers:
                            col_map[h] = headers.index(h) + 1
                    count = 0
                    for row in range(2, ws.max_row + 1):
                        pno = ws.cell(row=row, column=col_map.get("收款编号", 1)).value
                        if pno is None:
                            continue
                        try:
                            conn.execute("""
                                INSERT OR IGNORE INTO payments
                                (payment_no, contract_no, date, amount, method, remark)
                                VALUES (?,?,?,?,?,?)
                            """, (
                                str(pno or ""),
                                str(ws.cell(row=row, column=col_map.get("合同编号", 2)).value or ""),
                                str(ws.cell(row=row, column=col_map.get("收款日期", 3)).value or ""),
                                to_float(ws.cell(row=row, column=col_map.get("收款金额", 4)).value or 0),
                                str(ws.cell(row=row, column=col_map.get("付款方式", 5)).value or ""),
                                str(ws.cell(row=row, column=col_map.get("备注", 6)).value or ""),
                            ))
                            count += 1
                        except Exception as e:
                            self._log(f"⚠️ 收款迁移跳过 [{pno}]: {e}")
                    self._log(f"✅ 迁移收款: {count} 条")

                conn.commit()
            finally:
                conn.close()
                wb.close()

        self._log(f"🎉 迁移完成！")

    # ==================== 合同操作 ====================

    def add_contract(self, data: dict) -> None:
        """添加合同记录（自动检测并创建客户，自动去重）

        Args:
            data: 合同数据，需含合同编号

        Raises:
            ValueError: 合同编号为空
        """
        contract_no = data.get("合同编号", "")
        if not contract_no:
            raise ValueError("合同编号不能为空")

        # 去重检查 — 已存在则更新（保留未提供的字段）
        party = data.get("对方名称", "")
        existing = self.get_contracts()
        existing_contract = next((c for c in existing if c.get("合同编号") == contract_no), None)
        if existing_contract:
            self._log(f"🔄 合同 {contract_no} 已存在，更新中...")
            with self._db_lock:
                conn = self._connect()
                try:
                    conn.execute("""
                        UPDATE contracts SET
                            file_path = ?, my_role = ?, party = ?, amount = ?,
                            date = ?, content = ?, direction = ?,
                            delivery_address = ?, updated_at = datetime('now','localtime')
                        WHERE contract_no = ?
                    """, (
                        str(data.get("文件路径", "") or ""),
                        str(data.get("我方角色", "") or ""),
                        party,
                        to_float(data.get("合同金额", 0) or 0),
                        str(data.get("合同日期", "") or ""),
                        str(data.get("商品内容", "") or ""),
                        str(data.get("方向", "") or ""),
                        str(data.get("交货地址", "") or ""),
                        contract_no,
                    ))
                    conn.commit()
                finally:
                    conn.close()
            return

        # 自动检测：对方名称是否在客户表中，不在则自动创建
        if party:
            clients = self.get_clients()
            if not any(c.get("客户名称") == party for c in clients):
                self.add_client({"客户名称": party})

        with self._db_lock:
            conn = self._connect()
            try:
                conn.execute("""
                    INSERT INTO contracts
                        (contract_no, file_path, my_role, party, amount, date, content,
                         direction, invoiced_amount, invoice_status, remark,
                         received_amount, payment_status, delivery_address, paid_amount)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    contract_no,
                    str(data.get("文件路径", "") or ""),
                    str(data.get("我方角色", "") or ""),
                    party,
                    to_float(data.get("合同金额", 0) or 0),
                    str(data.get("合同日期", "") or ""),
                    str(data.get("商品内容", "") or ""),
                    str(data.get("方向", "") or ""),
                    to_float(data.get("已开票金额", 0) or 0),
                    str(data.get("开票状态", "未开票") or "未开票"),
                    str(data.get("备注", "") or ""),
                    to_float(data.get("已收金额", 0) or 0),
                    str(data.get("回款状态", "未回") or "未回"),
                    str(data.get("交货地址", "") or ""),
                    to_float(data.get("已付金额", 0) or 0),
                ))
                conn.commit()
            finally:
                conn.close()

    def get_contracts(self) -> list:
        """获取所有合同（附带客户信息）

        通过一次性加载所有客户到内存 dict 消除 N+1 查询瓶颈。

        Returns:
            list[dict]: 合同列表，每个合同附带 client 字段
        """
        conn = self._connect()
        try:
            rows = conn.execute("SELECT * FROM contracts ORDER BY contract_no").fetchall()
            # 一次性加载所有客户到内存，消除 N+1 查询瓶颈
            client_rows = conn.execute("SELECT * FROM clients").fetchall()
            client_map = {}
            for cr in client_rows:
                client_map[cr["name"]] = {
                    "客户名称": cr["name"],
                    "联系人": cr["contact"],
                    "电话": cr["phone"],
                    "邮箱": cr["email"],
                    "地址": cr["address"],
                    "备注": cr["remark"],
                    "创建日期": cr["created_date"],
                }
            contracts = []
            for r in rows:
                c = {
                    "合同编号": r["contract_no"],
                    "文件路径": r["file_path"],
                    "我方角色": r["my_role"],
                    "对方名称": r["party"],
                    "合同金额": r["amount"],
                    "合同日期": r["date"],
                    "商品内容": r["content"],
                    "方向": r["direction"],
                    "已开票金额": r["invoiced_amount"],
                    "开票状态": r["invoice_status"],
                    "备注": r["remark"],
                    "已收金额": r["received_amount"],
                    "回款状态": r["payment_status"],
                    "已付金额": r["paid_amount"] if "paid_amount" in r.keys() else 0,
                    "交货地址": r["delivery_address"] if "delivery_address" in r.keys() else "",
                }
                # 附带客户信息（从内存 dict 查找，O(1)）
                party = c.get("对方名称", "")
                c["client"] = client_map.get(party, {})
                contracts.append(c)
            return contracts
        finally:
            conn.close()

    def delete_contract(self, contract_no: str):
        """删除合同（按合同编号）

        Args:
            contract_no: 合同编号

        Raises:
            ValueError: 未找到指定合同
        """
        with self._db_lock:
            conn = self._connect()
            try:
                cur = conn.execute("DELETE FROM contracts WHERE contract_no = ?", (contract_no,))
                if cur.rowcount == 0:
                    raise ValueError(f"未找到合同: {contract_no}")
                conn.commit()
            finally:
                conn.close()

    def update_contract_meta(self, data: dict) -> None:
        """更新合同元数据（金额、状态、备注等），不修改文件路径

        Args:
            data: 合同数据，需含合同编号。支持字段：对方名称, 方向, 合同金额,
                  已收金额, 回款状态, 开票状态, 商品内容, 交货地址, 备注

        Raises:
            ValueError: 合同编号为空或未找到
        """
        contract_no = data.get("合同编号", "")
        if not contract_no:
            raise ValueError("合同编号不能为空")

        with self._db_lock:
            conn = self._connect()
            try:
                # 先检查是否存在
                existing = conn.execute(
                    "SELECT contract_no FROM contracts WHERE contract_no = ?",
                    (contract_no,)
                ).fetchone()
                if not existing:
                    raise ValueError(f"未找到合同: {contract_no}")

                conn.execute("""
                    UPDATE contracts SET
                        party = ?,
                        direction = ?,
                        amount = ?,
                        received_amount = ?,
                        payment_status = ?,
                        invoice_status = ?,
                        content = ?,
                        delivery_address = ?,
                        remark = ?,
                        updated_at = datetime('now','localtime')
                    WHERE contract_no = ?
                """, (
                    str(data.get("对方名称", "") or ""),
                    str(data.get("方向", "") or ""),
                    to_float(data.get("合同金额", 0) or 0),
                    to_float(data.get("已收金额", 0) or 0),
                    str(data.get("回款状态", "未回") or "未回"),
                    str(data.get("开票状态", "未开票") or "未开票"),
                    str(data.get("商品内容", "") or ""),
                    str(data.get("交货地址", "") or ""),
                    str(data.get("备注", "") or ""),
                    contract_no,
                ))
                conn.commit()
                self._log(f"📝 合同元数据已更新: {contract_no}")
            except Exception:
                raise
            finally:
                conn.close()

    def update_contract_paid_amount(self, contract_no: str, paid_amount: float) -> bool:
        """更新合同的已付金额

        Args:
            contract_no: 合同编号
            paid_amount: 已付金额

        Returns:
            True 成功, False 未找到合同
        """
        with self._db_lock:
            conn = self._connect()
            try:
                cur = conn.execute(
                    "UPDATE contracts SET paid_amount = ?, updated_at = datetime('now','localtime') WHERE contract_no = ?",
                    (to_float(paid_amount or 0), contract_no)
                )
                conn.commit()
                if cur.rowcount == 0:
                    self._log(f"⚠️ 未找到合同 {contract_no}，无法更新已付金额")
                    return False
                self._log(f"💰 已更新合同已付金额: {contract_no} = ¥{float(paid_amount or 0):,.0f}")
                return True
            finally:
                conn.close()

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

        with self._db_lock:
            conn = self._connect()
            try:
                write_off = str(data.get("销账标记", "") or "")
                if not write_off:
                    write_off = "已销账" if data.get("关联合同编号") else "未销账"

                conn.execute("""
                    INSERT INTO invoices
                        (invoice_no, date, contract_no, amount, my_role, party,
                         write_off, file_path)
                    VALUES (?,?,?,?,?,?,?,?)
                """, (
                    invoice_no,
                    str(data.get("开票日期", "") or ""),
                    str(data.get("关联合同编号", "") or ""),
                    to_float(data.get("发票金额", 0) or 0),
                    str(data.get("我方角色", "") or ""),
                    str(data.get("对方名称", "") or ""),
                    write_off,
                    str(data.get("文件路径", "") or ""),
                ))
                conn.commit()
            finally:
                conn.close()

    def get_invoices(self) -> list:
        """获取所有发票"""
        conn = self._connect()
        try:
            rows = conn.execute("SELECT * FROM invoices ORDER BY invoice_no").fetchall()
            return [{
                "发票号码": r["invoice_no"],
                "开票日期": r["date"],
                "关联合同编号": r["contract_no"],
                "发票金额": r["amount"],
                "我方角色": r["my_role"],
                "对方名称": r["party"],
                "销账标记": r["write_off"],
                "文件路径": r["file_path"],
            } for r in rows]
        finally:
            conn.close()

    def get_invoice_by_no(self, invoice_no: str) -> dict | None:
        """根据发票号码查询单张发票

        Args:
            invoice_no: 发票号码

        Returns:
            发票字典，未找到则返回 None
        """
        conn = self._connect()
        try:
            r = conn.execute(
                "SELECT * FROM invoices WHERE invoice_no=?", (invoice_no,)
            ).fetchone()
            if r is None:
                return None
            return {
                "发票号码": r["invoice_no"],
                "开票日期": r["date"],
                "关联合同编号": r["contract_no"],
                "发票金额": r["amount"],
                "我方角色": r["my_role"],
                "对方名称": r["party"],
                "销账标记": r["write_off"],
                "文件路径": r["file_path"],
            }
        finally:
            conn.close()

    def delete_invoice(self, invoice_no: str):
        """删除发票（按发票号码），同时回滚关联合同的已开票金额和开票状态

        Args:
            invoice_no: 要删除的发票号码

        Raises:
            ValueError: 未找到指定发票
        """
        with self._db_lock:
            conn = self._connect()
            try:
                # 先查找发票的关联合同和金额
                row = conn.execute(
                    "SELECT contract_no, amount FROM invoices WHERE invoice_no = ?",
                    (invoice_no,)
                ).fetchone()
                if row is None:
                    raise ValueError(f"未找到发票: {invoice_no}")

                linked_contract_no = row["contract_no"] or ""
                invoice_amount = to_decimal(row["amount"] or 0)

                # 删除发票
                conn.execute("DELETE FROM invoices WHERE invoice_no = ?", (invoice_no,))

                # 如果发票关联了合同，回滚合同的已开票金额和开票状态
                if linked_contract_no:
                    self._rollback_invoice_status(conn, linked_contract_no, invoice_amount)

                conn.commit()
            finally:
                conn.close()

    def _rollback_invoice_status(self, conn, contract_no: str, invoice_amount):
        """回滚合同的已开票金额和开票状态"""
        row = conn.execute(
            "SELECT amount, invoiced_amount FROM contracts WHERE contract_no = ?",
            (contract_no,)
        ).fetchone()
        if row is None:
            self._log(f"⚠️ 未找到合同 {contract_no}，无法回滚开票状态")
            return

        total = to_decimal(row["amount"] or 0)
        current_invoiced = to_decimal(row["invoiced_amount"] or 0)
        new_invoiced = max(zero(), current_invoiced - invoice_amount)

        if new_invoiced <= 0:
            new_status = "未开票"
        else:
            ratio = new_invoiced / total if total > 0 else 0
            new_status = "已开完" if ratio >= 0.99 else "部分开票"

        conn.execute(
            "UPDATE contracts SET invoiced_amount = ?, invoice_status = ? WHERE contract_no = ?",
            (float(new_invoiced), new_status, contract_no)
        )

    # ==================== 发票匹配与销账 ====================

    def match_contract(self, company_name: str, amount: Decimal) -> dict:
        """根据对方名称和金额匹配合同"""
        contracts = self.get_contracts()
        best_match = None

        for c in contracts:
            # 名称匹配（模糊）
            if company_name and (company_name in str(c.get("对方名称", ""))
                                 or str(c.get("对方名称", "")) in company_name):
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
        with self._db_lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT amount, invoiced_amount FROM contracts WHERE contract_no = ?",
                    (contract_no,)
                ).fetchone()
                if row is None:
                    self._log(f"⚠️ 未找到合同 {contract_no}，无法更新开票状态")
                    return False

                current_invoiced = to_decimal(row["invoiced_amount"] or 0)
                new_invoiced = current_invoiced + to_decimal(invoice_amount)
                total = to_decimal(row["amount"] or 1)
                ratio = new_invoiced / total if total > 0 else 0

                if ratio >= 0.99:
                    new_status = "已开完"
                elif ratio > 0:
                    new_status = "部分开票"
                else:
                    new_status = "未开票"

                conn.execute(
                    "UPDATE contracts SET invoiced_amount = ?, invoice_status = ? WHERE contract_no = ?",
                    (float(new_invoiced), new_status, contract_no)
                )
                conn.commit()
                return True
            finally:
                conn.close()

    def update_invoice_contract(self, invoice_no: str, contract_no: str) -> bool:
        """更新发票的关联合同编号

        Args:
            invoice_no: 发票号码
            contract_no: 要关联的合同编号

        Returns:
            True 成功, False 未找到发票
        """
        with self._db_lock:
            conn = self._connect()
            try:
                cur = conn.execute(
                    "UPDATE invoices SET contract_no = ? WHERE invoice_no = ?",
                    (contract_no, invoice_no)
                )
                conn.commit()
                if cur.rowcount == 0:
                    self._log(f"⚠️ 未找到发票 {invoice_no}，无法关联合同")
                    return False
                self._log(f"🔗 发票 {invoice_no} → 合同 {contract_no}")
                return True
            finally:
                conn.close()

    # ==================== 收款管理 ====================

    def _compute_payment_status(self, received_amount, contract_amount) -> str:
        """根据已收金额和合同金额计算回款状态"""
        if received_amount <= zero():
            return "未回"
        if contract_amount > zero() and received_amount >= contract_amount * Decimal('0.99'):
            return "已结清"
        return "部分"

    def add_payment(self, data: dict) -> None:
        """记录收款 + 更新合同已收金额和回款状态

        Args:
            data: 收款数据

        Raises:
            ValueError: 收款编号已存在 或 未找到对应合同
        """
        with self._db_lock:
            conn = self._connect()
            try:
                payment_no = str(data.get("收款编号", "") or "")
                contract_no = str(data.get("合同编号", "") or "")
                payment_amount = to_decimal(data.get("收款金额", 0) or 0)

                # 检查收款编号唯一性
                existing = conn.execute(
                    "SELECT 1 FROM payments WHERE payment_no = ?", (payment_no,)
                ).fetchone()
                if existing:
                    raise ValueError(f"收款编号已存在: {payment_no}")

                conn.execute("""
                    INSERT INTO payments
                        (payment_no, contract_no, date, amount, method, remark)
                    VALUES (?,?,?,?,?,?)
                """, (
                    payment_no,
                    contract_no,
                    str(data.get("收款日期", "") or ""),
                    float(payment_amount),
                    str(data.get("付款方式", "") or ""),
                    str(data.get("备注", "") or ""),
                ))

                # 更新合同的已收金额和回款状态
                self._update_contract_payment(conn, contract_no, payment_amount)

                conn.commit()
                self._log(f"💰 收款已记录: 合同 {contract_no} +¥{payment_amount:,.0f}")
            finally:
                conn.close()

    def _update_contract_payment(self, conn, contract_no: str, payment_amount):
        """更新合同的已收金额和回款状态"""
        row = conn.execute(
            "SELECT amount, received_amount FROM contracts WHERE contract_no = ?",
            (contract_no,)
        ).fetchone()
        if row is None:
            raise ValueError(f"未找到合同: {contract_no}")

        current_received = to_decimal(row["received_amount"] or 0)
        new_received = current_received + payment_amount
        total = to_decimal(row["amount"] or 0)
        new_status = self._compute_payment_status(new_received, total)

        conn.execute(
            "UPDATE contracts SET received_amount = ?, payment_status = ? WHERE contract_no = ?",
            (float(new_received), new_status, contract_no)
        )

    def get_payments(self, contract_no: str = None) -> list:
        """获取收款记录列表

        Args:
            contract_no: 可选，按合同编号过滤

        Returns:
            收款记录列表
        """
        conn = self._connect()
        try:
            if contract_no:
                rows = conn.execute(
                    "SELECT * FROM payments WHERE contract_no = ? ORDER BY id",
                    (contract_no,)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM payments ORDER BY id").fetchall()

            return [{
                "收款编号": r["payment_no"],
                "合同编号": r["contract_no"],
                "收款日期": r["date"],
                "收款金额": r["amount"],
                "付款方式": r["method"],
                "备注": r["remark"],
            } for r in rows]
        finally:
            conn.close()

    def update_invoice_write_off(self, invoice_no: str, status: str):
        """更新发票销账标记

        Args:
            invoice_no: 发票号码
            status: 新状态（'未销账' 或 '已销账'）
        """
        with self._db_lock:
            conn = self._connect()
            try:
                conn.execute(
                    "UPDATE invoices SET write_off=? WHERE invoice_no=?",
                    (status, invoice_no)
                )
                conn.commit()
            finally:
                conn.close()

    # ==================== Dashboard 汇总 ====================

    def get_receivable_aging(self, contracts=None) -> dict:
        """计算应收账龄分析"""
        if contracts is None:
            contracts = self.get_contracts()
        today = datetime.now()
        aging = {
            "aging_30": Decimal('0'), "aging_60": Decimal('0'),
            "aging_90": Decimal('0'), "aging_90plus": Decimal('0')
        }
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

            date_str = str(c.get("合同日期", "") or "")
            if not date_str:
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

    def get_dashboard_summary(self, contracts=None, invoices=None) -> dict:
        """获取Dashboard所需汇总数据"""
        if contracts is None:
            contracts = self.get_contracts()
        if invoices is None:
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

        # 库存预警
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
            pass

        total_received_d = sum(
            to_decimal(c.get("已收金额", 0) or 0)
            for c in contracts if c.get("方向") == "应收"
        )
        total_unpaid_d = max(zero(), total_receivable - total_received_d)

        # 已付金额（应付方向合同已支付金额）
        total_paid_d = sum(
            to_decimal(c.get("已付金额", 0) or 0)
            for c in contracts if c.get("方向") == "应付"
        )
        # 待确认出账：应付方向合同金额 - 已付金额
        total_pending_paid_d = max(zero(), total_payable - total_paid_d)

        return {
            "total_receivable": float(total_receivable),
            "total_payable": float(total_payable),
            "net": float(total_receivable - total_payable),
            "total_received": float(total_received_d),
            "total_unpaid": float(total_unpaid_d),
            "contract_count": len(contracts),
            "invoice_count": len(invoices),
            "pending_invoice": pending,
            "total_paid": float(total_paid_d),
            "pending_paid": float(total_pending_paid_d),
            "alerts": alerts,
        }

    def get_pending_invoice_contracts(self, contracts=None, limit=5) -> list:
        """获取待开票合同列表"""
        if contracts is None:
            contracts = self.get_contracts()
        pending_statuses = ("未开票", "部分开票", None, "")
        pending = [
            c for c in contracts
            if c.get("方向") == "应收"
            and c.get("开票状态", "") in pending_statuses
        ]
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

    def get_unlinked_invoices(self, invoices=None, limit=5) -> list:
        """获取未销账/未关联发票列表"""
        if invoices is None:
            invoices = self.get_invoices()
        unlinked = [
            inv for inv in invoices
            if inv.get("销账标记") == "未销账" or not inv.get("关联合同编号")
        ]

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

    # ==================== 图表数据 ====================

    def get_chart_data(self, contracts=None, invoices=None) -> dict:
        """获取ECharts图表所需数据"""
        if contracts is None:
            contracts = self.get_contracts()
        if invoices is None:
            invoices = self.get_invoices()

        # ---- 月度销售趋势 ----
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
                try:
                    dt = datetime.strptime(date_str[:10], "%Y/%m/%d")
                except (ValueError, IndexError):
                    continue
            if (today.year - dt.year) * 12 + (today.month - dt.month) > 12:
                continue
            month_key = dt.strftime("%Y-%m")
            amount = to_decimal(c.get("合同金额", 0) or 0)
            month_revenue[month_key] = month_revenue.get(month_key, Decimal('0')) + amount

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

        # ---- 饼图 ----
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
        total_paid = sum(
            to_decimal(c.get("已付金额", 0) or 0)
            for c in contracts if c.get("方向") == "应付"
        )

        return {
            "monthly_trend": monthly_trend,
            "pie": {
                "receivable": float(total_receivable),
                "payable": float(total_payable),
                "received": float(total_received),
                "paid": float(total_paid),
            },
        }

    # ==================== 销售报表 ====================

    @staticmethod
    def _extract_brand(content: str) -> str:
        """从商品内容中提取品牌/产品型号"""
        if not content:
            return "未知"
        s = str(content).strip()
        for sep in (' ', '/', '，', ','):
            if sep in s:
                parts = s.split(sep, 1)
                if parts[0] and not parts[0].replace('.', '').replace('×', '').isdigit():
                    return parts[0].strip()
        return s[:30] if s else "未知"

    def get_report_data(self, start="", end="", client="", brand="", direction="") -> dict:
        """获取销售报表数据（自动过滤已删除客户）"""
        # 加载活跃客户清单，用于过滤已删除客户
        active_clients = set()
        for cli in self.get_clients():
            name = cli.get("客户名称", "").strip()
            if name:
                active_clients.add(name)

        contracts = self.get_contracts()
        rows = []

        for c in contracts:
            if direction and c.get("方向", "") != direction:
                continue
            client_name = c.get("对方名称", "") or ""
            # 交叉过滤：如果合同关联的客户已从客户清单中删除，则跳过
            if client_name and client_name not in active_clients:
                continue
            if client and client not in client_name:
                continue
            prod_brand = self._extract_brand(c.get("商品内容", ""))
            if brand and brand not in prod_brand:
                continue

            date_str = str(c.get("合同日期", "") or "")
            if date_str:
                try:
                    dt = date_str[:10].replace("/", "-")
                    ym = dt[:7].replace("-", "")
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
        total = float(sum(to_decimal(item["amount"]) for item in summary))

        return {"summary": summary, "total": total}

    # ==================== 产品价格表 ====================

    def get_products(self) -> list:
        """获取所有产品价格"""
        conn = self._connect()
        try:
            rows = conn.execute("SELECT * FROM products ORDER BY id").fetchall()
            return [{
                "产品型号": r["model"],
                "规格": r["spec"],
                "单价": r["unit_price"],
                "功率(W)": r["power"],
                "库存数量": r["stock"],
                "安全库存": r["safety_stock"],
                "备注": r["remark"],
                "类别": r["category"],
            } for r in rows]
        finally:
            conn.close()

    def replace_all_products(self, products: list) -> None:
        """替换全部产品列表

        Args:
            products: 产品列表，每项为 dict
        """
        with self._db_lock:
            conn = self._connect()
            try:
                conn.execute("DELETE FROM products")
                for prod in products:
                    conn.execute("""
                        INSERT INTO products
                            (model, spec, unit_price, power, stock, safety_stock, remark, category)
                        VALUES (?,?,?,?,?,?,?,?)
                    """, (
                        str(prod.get("产品型号", "") or ""),
                        str(prod.get("规格", "") or ""),
                        to_float(prod.get("单价", 0) or 0),
                        to_float(prod.get("功率(W)", 0) or 0),
                        to_float(prod.get("库存数量", 0) or 0),
                        to_float(prod.get("安全库存", 0) or 0),
                        str(prod.get("备注", "") or ""),
                        str(prod.get("类别", "") or ""),
                    ))
                conn.commit()
            finally:
                conn.close()

    # ==================== 客户信息 ====================

    def add_client(self, data: dict) -> None:
        """添加客户记录"""
        with self._db_lock:
            conn = self._connect()
            try:
                name = str(data.get("客户名称", "") or "")
                conn.execute("""
                    INSERT OR IGNORE INTO clients
                        (name, contact, phone, email, address, remark, created_date)
                    VALUES (?,?,?,?,?,?,?)
                """, (
                    name,
                    str(data.get("联系人", "") or ""),
                    str(data.get("电话", "") or ""),
                    str(data.get("邮箱", "") or ""),
                    str(data.get("地址", "") or ""),
                    str(data.get("备注", "") or ""),
                    str(data.get("创建日期", datetime.now().strftime("%Y-%m-%d")) or ""),
                ))
                conn.commit()
                if conn.total_changes > 0:
                    self._log(f"👤 已添加客户: {name}")
            finally:
                conn.close()

    def get_clients(self) -> list:
        """获取所有客户"""
        conn = self._connect()
        try:
            rows = conn.execute("SELECT * FROM clients ORDER BY name").fetchall()
            return [{
                "客户名称": r["name"],
                "联系人": r["contact"],
                "电话": r["phone"],
                "邮箱": r["email"],
                "地址": r["address"],
                "备注": r["remark"],
                "创建日期": r["created_date"],
            } for r in rows]
        except Exception:
            return []
        finally:
            conn.close()

    def update_client(self, name: str, data: dict) -> bool:
        """更新客户信息（按客户名称匹配）

        Args:
            name: 原客户名称
            data: 要更新的字段

        Returns:
            True 成功, False 未找到
        """
        with self._db_lock:
            conn = self._connect()
            try:
                # 查找客户
                row = conn.execute(
                    "SELECT id FROM clients WHERE name = ?", (name,)
                ).fetchone()
                if row is None:
                    self._log(f"⚠️ 未找到客户: {name}")
                    return False

                updates = []
                params = []
                field_map = {
                    "客户名称": "name", "联系人": "contact", "电话": "phone",
                    "邮箱": "email", "地址": "address", "备注": "remark",
                    "创建日期": "created_date",
                }
                for cn, db_col in field_map.items():
                    if cn in data:
                        updates.append(f"{db_col} = ?")
                        params.append(str(data[cn]) or "")

                if updates:
                    params.append(row["id"])
                    conn.execute(
                        f"UPDATE clients SET {', '.join(updates)} WHERE id = ?",
                        params
                    )
                    conn.commit()

                self._log(f"👤 已更新客户: {name}")
                return True
            finally:
                conn.close()

    def delete_client(self, name: str):
        """删除客户（按客户名称）

        Raises:
            ValueError: 未找到指定客户
        """
        with self._db_lock:
            conn = self._connect()
            try:
                cur = conn.execute("DELETE FROM clients WHERE name = ?", (name,))
                if cur.rowcount == 0:
                    raise ValueError(f"未找到客户: {name}")
                conn.commit()
                self._log(f"👤 已删除客户: {name}")
            finally:
                conn.close()

    def get_client_by_name(self, name: str) -> dict:
        """根据客户名称查找客户信息"""
        clients = self.get_clients()
        for c in clients:
            if c.get("客户名称") == name:
                return c
        return {}

    # ==================== 日志 ====================

    def _log(self, msg: str):
        """写操作日志"""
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
    db_path = "/tmp/test_ups.db"
    if os.path.exists(db_path):
        os.remove(db_path)

    dm = DatabaseManager(db_path)
    print(f"✅ SQLite 数据库已创建: {db_path}")

    # 测试添加合同
    dm.add_contract({
        "合同编号": "HT-2026-001",
        "对方名称": "南京XX科技有限公司",
        "合同金额": 48000,
        "合同日期": "2026-05-01",
        "商品内容": "UPS-500A ×3",
        "我方角色": "销售方",
        "方向": "应收",
    })

    dm.add_contract({
        "合同编号": "HT-2026-002",
        "对方名称": "深圳YY电子有限公司",
        "合同金额": 25000,
        "合同日期": "2026-05-10",
        "商品内容": "电池组 ×10",
        "我方角色": "购买方",
        "方向": "应付",
    })

    print(f"合同数: {len(dm.get_contracts())}")

    # 测试Dashboard汇总
    summary = dm.get_dashboard_summary()
    print(f"总应收: ¥{summary['total_receivable']:,.0f}")
    print(f"总应付: ¥{summary['total_payable']:,.0f}")
    print(f"净额: ¥{summary['net']:,.0f}")

    # 测试发票匹配
    matched = dm.match_contract("南京XX科技", 48000)
    print(f"匹配结果: {matched.get('合同编号') if matched else '无'}")

    if matched:
        dm.update_invoice_status("HT-2026-001", 48000)
        contracts = dm.get_contracts()
        for c in contracts:
            if c["合同编号"] == "HT-2026-001":
                print(f"开票状态: {c['开票状态']}")

    # 测试产品
    dm.replace_all_products([
        {"产品型号": "UPS-500A", "规格": "500VA/300W", "单价": 1500, "功率(W)": 300,
         "库存数量": 20, "安全库存": 10, "备注": "", "类别": "UPS主机"},
    ])
    print(f"产品数: {len(dm.get_products())}")

    # 测试客户
    dm.add_client({"客户名称": "南京XX科技有限公司", "联系人": "张经理"})
    print(f"客户数: {len(dm.get_clients())}")
    client = dm.get_client_by_name("南京XX科技有限公司")
    print(f"客户: {client.get('客户名称')}")

    # 测试收款
    dm.add_payment({
        "收款编号": "SK-20260531-0001",
        "合同编号": "HT-2026-001",
        "收款日期": "2026-05-31",
        "收款金额": 24000,
        "付款方式": "转账",
        "备注": "首期款",
    })
    print(f"收款数: {len(dm.get_payments())}")

    # 清理
    if os.path.exists(db_path):
        os.remove(db_path)

    print("✅ 所有测试通过！")
