#!/usr/bin/env python3
"""UPS销售管理系统 - Flask Web 版
运行：python3 app.py
访问：http://localhost:5000
"""

import os, sys, json, tempfile, shutil, re
from datetime import datetime, timedelta

# 后端模块
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'backend'))
from flask import Flask, render_template, request, jsonify, send_file, url_for, session, redirect, make_response
try:
    import waitress  # 生产级WSGI服务器，支持多线程并发
except ImportError:
    waitress = None
from config import *

# 登录配置（SECRET_KEY + 密码哈希）
from app_config import SECRET_KEY, UPS_PASSWORD_HASH
from werkzeug.security import check_password_hash

from database import DatabaseManager, get_db_path
from parsers import extract_pdf_text, detect_document_type, parse_contract, parse_invoice, determine_role
from report_generator import ReportGenerator, ReconciliationGenerator, ContractGenerator
from money_utils import to_decimal, to_float, zero

app = Flask(__name__)
app.secret_key = SECRET_KEY
app.config['MAX_CONTENT_LENGTH'] = 20 * 1024 * 1024  # 20MB

# ========== 安全工具 ==========
from werkzeug.utils import secure_filename

def _safe_serve(dir_path, filename, as_attachment=False):
    """安全地提供文件下载/预览，防止路径遍历攻击"""
    # 防路径遍历（而非禁用中文文件名）
    if '..' in filename or '/' in filename or '\\' in filename:
        return '非法文件名', 400
    filepath = os.path.normpath(os.path.join(dir_path, filename))
    if not filepath.startswith(os.path.abspath(dir_path)):
        return '禁止访问', 403
    if not os.path.isfile(filepath):
        return '文件不存在', 404
    return send_file(filepath, as_attachment=as_attachment) if as_attachment else send_file(filepath, mimetype='application/pdf')

def safe_filename(filename):
    """安全文件名：保留中文/字母/数字，移除路径穿越字符，防止文件覆盖"""
    filename = os.path.basename(filename)
    filename = filename.replace('..', '').replace('~', '')
    filename = filename.replace(' ', '_')
    safe = re.sub(r'[^\w\u4e00-\u9fff\-.()（）]', '_', filename)
    safe = re.sub(r'_+', '_', safe)
    safe = safe.strip('. _')
    if not safe or safe.lower() in ('.pdf', 'pdf', ''):
        safe = f"file_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
    if len(safe) > 200:
        name, ext = os.path.splitext(safe)
        safe = name[:200 - len(ext)] + ext
    return safe

# ========== 线程安全 ==========
import threading
_db_lock = threading.Lock()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, 'uploads')
os.makedirs(UPLOAD_DIR, exist_ok=True)

# 全局 DatabaseManager 实例
_db_mgr = None
def get_excel():
    global _db_mgr
    if _db_mgr is None:
        with _db_lock:
            if _db_mgr is None:
                _db_mgr = DatabaseManager()
    return _db_mgr


# ==================== 日志缓存（线程安全）====================
_log_buffer = []
_log_buffer_lock = threading.Lock()
def log_action(msg):
    now = datetime.now().strftime("%H:%M:%S")
    line = f"[{now}] {msg}"
    with _log_buffer_lock:
        _log_buffer.append(line)
        if len(_log_buffer) > 100:
            _log_buffer.pop(0)
    try:
        log_dir = LOG_DIR
        os.makedirs(log_dir, exist_ok=True)
        with open(os.path.join(log_dir, datetime.now().strftime("%Y-%m-%d.log")), "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass


def _read_recent_log(keyword=None, tail=20):
    """从近 7 天磁盘日志文件中读取日志行

    Args:
        keyword: 可选关键词，仅返回包含该关键词的行
        tail: 返回最近的行数上限

    Returns:
        匹配的日志行列表，最多 tail 条
    """
    lines = []
    today = datetime.now()
    for i in range(6, -1, -1):
        day = today - timedelta(days=i)
        fpath = os.path.join(LOG_DIR, day.strftime("%Y-%m-%d.log"))
        if os.path.isfile(fpath):
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    for line in f:
                        line_str = line.strip()
                        if line_str and (keyword is None or keyword in line_str):
                            lines.append(line_str)
            except (OSError, UnicodeDecodeError):
                # 文件编码/权限异常时跳过该文件，不影响其他文件
                continue
    return lines[-tail:][::-1]


# ==================== 登录保护 ====================
LOGIN_EXEMPT_PATHS = ['/login', '/static', '/logout', '/service-worker.js']

@app.before_request
def require_login():
    """拦截未登录请求，白名单内的路径放行"""
    path = request.path.rstrip('/') or '/'
    if any(path.startswith(ex) for ex in LOGIN_EXEMPT_PATHS):
        return None
    if session.get('logged_in'):
        return None
    if path.startswith('/api/'):
        return jsonify({'error': '未登录，请先访问 /login'}), 401
    return redirect('/login')


# ==================== 登录/登出 ====================
@app.route('/login', methods=['GET', 'POST'])
def login():
    """登录页面"""
    if request.method == 'POST':
        pwd = request.form.get('password', '')
        if check_password_hash(UPS_PASSWORD_HASH, pwd):
            session['logged_in'] = True
            session.permanent = False
            next_url = request.args.get('next', '/')
            resp = redirect(next_url)
            resp.headers['Cache-Control'] = 'no-store'
            return resp
        resp = make_response(render_template('login.html', error='密码错误，请重试'))
        resp.headers['Cache-Control'] = 'no-store'
        return resp
    if session.get('logged_in'):
        return redirect('/')
    resp = make_response(render_template('login.html'))
    resp.headers['Cache-Control'] = 'no-store'
    return resp

@app.route('/logout')
def logout():
    """登出 — 清除 session"""
    session.clear()
    return redirect('/login')


# ==================== PWA: Service Worker ====================
@app.route('/service-worker.js')
def service_worker():
    """PWA Service Worker — 启用离线缓存和全屏APP体验"""
    resp = make_response(app.send_static_file('sw.js'))
    resp.headers['Content-Type'] = 'text/javascript; charset=utf-8'
    resp.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    resp.headers['Service-Worker-Allowed'] = '/'
    return resp


# ==================== 页面路由 ====================
@app.route('/')
def index():
    return render_template('index.html', active_page='dashboard')

@app.route('/upload')
def upload():
    return render_template('upload.html', active_page='upload')

@app.route('/data')
def data_view():
    return render_template('data.html', active_page='data')

@app.route('/contract')
def contract_view():
    return render_template('contract.html', active_page='contract')

@app.route('/quotation')
def quotation():
    return render_template('quotation.html', active_page='quotation')

@app.route('/quote-contract')
def quote_contract_view():
    return render_template('quote_contract.html', active_page='quote_contract')


# ==================== 合同/发票数据接口 ====================
@app.route('/api/contracts')
def api_contracts():
    """获取合同列表（支持?direction=应收/应付 过滤）"""
    em = get_excel()
    contracts = em.get_contracts()
    direction = request.args.get('direction', '')
    if direction:
        contracts = [c for c in contracts if c.get('方向','') == direction]
    if request.args.get('pending') == '1':
        contracts = [c for c in contracts if c.get('开票状态','') in ('未开票','部分开票',None,'')]
    return jsonify(contracts)


@app.route('/api/invoices')
def api_invoices():
    """获取发票列表"""
    em = get_excel()
    return jsonify(em.get_invoices())


@app.route('/api/contracts/delete', methods=['POST'])
def api_delete_contract():
    """删除合同（按合同编号）"""
    no = request.get_json().get('contract_no', '')
    if not no:
        return jsonify({'error': '缺少合同编号'}), 400
    em = get_excel()
    try:
        em.delete_contract(no)
        log_action(f"🗑️ 已删除合同: {no}")
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/contracts/update', methods=['POST'])
def api_update_contract():
    """更新合同元数据（金额、状态、备注等）"""
    data = request.get_json()
    if not data or not data.get('合同编号'):
        return jsonify({'error': '缺少合同编号'}), 400
    em = get_excel()
    try:
        em.update_contract_meta(data)
        log_action(f"📝 已更新合同: {data['合同编号']}")
        return jsonify({'success': True})
    except ValueError as e:
        return jsonify({'error': str(e)}), 404
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/contracts/set-paid-amount', methods=['POST'])
def api_set_paid_amount():
    """设置合同的已付金额"""
    data = request.get_json()
    if not data or not data.get('contract_no'):
        return jsonify({'error': '缺少合同编号'}), 400
    contract_no = data['contract_no']
    paid_amount = float(data.get('paid_amount', 0) or 0)
    em = get_excel()
    try:
        ok = em.update_contract_paid_amount(contract_no, paid_amount)
        if not ok:
            return jsonify({'error': f'未找到合同: {contract_no}'}), 404
        log_action(f"💰 设置已付金额: {contract_no} = ¥{paid_amount:,.0f}")
        return jsonify({'success': True, 'message': f'合同 {contract_no} 已付金额已更新'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/invoices/delete', methods=['POST'])
def api_delete_invoice():
    """删除发票（按发票号码）"""
    no = request.get_json().get('invoice_no', '')
    if not no:
        return jsonify({'error': '缺少发票号码'}), 400
    em = get_excel()
    try:
        em.delete_invoice(no)
        log_action(f"🗑️ 已删除发票: {no}")
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/contract-detail')
def api_contract_detail():
    """获取合同详情（含关联发票、金额汇总）"""
    contract_no = request.args.get('contract_no', '')
    if not contract_no:
        return jsonify({'error': '缺少 contract_no 参数'}), 400

    em = get_excel()
    contracts = em.get_contracts()
    invoices = em.get_invoices()

    contract = None
    for c in contracts:
        if c.get('合同编号', '') == contract_no:
            contract = c
            break

    if not contract:
        return jsonify({'error': f'未找到合同: {contract_no}'}), 404

    related_invoices = []
    total_invoiced = zero()
    for inv in invoices:
        if inv.get('关联合同编号', '') == contract_no:
            inv_amt = to_decimal(inv.get('发票金额', 0) or 0)
            total_invoiced += inv_amt
            related_invoices.append({
                '发票号码': inv.get('发票号码', ''),
                '发票金额': to_float(inv_amt),
                '开票日期': inv.get('开票日期', ''),
                '销账标记': inv.get('销账标记', ''),
                '文件路径': inv.get('文件路径', ''),
            })

    contract_amount = to_decimal(contract.get('合同金额', 0) or 0)
    remaining = max(zero(), contract_amount - total_invoiced)
    pdf_path = contract.get('文件路径', '')
    has_pdf = bool(pdf_path)

    return jsonify({
        'contract': {
            '合同编号': contract.get('合同编号', ''),
            '对方名称': contract.get('对方名称', ''),
            '合同金额': to_float(contract_amount),
            '合同日期': contract.get('合同日期', ''),
            '商品内容': contract.get('商品内容', ''),
            '方向': contract.get('方向', ''),
            '已开票金额': to_float(to_decimal(contract.get('已开票金额', 0) or 0)),
            '开票状态': contract.get('开票状态', ''),
            '已收金额': to_float(to_decimal(contract.get('已收金额', 0) or 0)),
            '回款状态': contract.get('回款状态', ''),
            '已付金额': to_float(to_decimal(contract.get('已付金额', 0) or 0)),
            '文件路径': pdf_path,
        },
        'invoices': related_invoices,
        'total_invoiced': to_float(total_invoiced),
        'remaining': to_float(remaining),
        'has_pdf': has_pdf,
    })


# ==================== CSV 导出 ====================
def _to_csv(rows, columns):
    """将数据行转换为 CSV 字符串"""
    import csv, io
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(columns)
    for row in rows:
        writer.writerow([str(row.get(col, '') or '') for col in columns])
    return output.getvalue()


@app.route('/api/contracts/export')
def api_contracts_export():
    """导出合同 CSV"""
    em = get_excel()
    contracts = em.get_contracts()

    search = request.args.get('search', '').strip()
    direction = request.args.get('direction', '').strip()
    status = request.args.get('status', '').strip()
    sort_field = request.args.get('sort', '').strip()
    sort_order = request.args.get('order', 'asc').strip()

    if search:
        contracts = [c for c in contracts if (
            search in str(c.get('合同编号', '') or '')
            or search in str(c.get('对方名称', '') or '')
            or search in str(c.get('商品内容', '') or '')
        )]
    if direction:
        contracts = [c for c in contracts if c.get('方向', '') == direction]
    if status:
        contracts = [c for c in contracts if c.get('开票状态', '') == status]

    if sort_field:
        def _sort_key(c):
            val = c.get(sort_field, '') or ''
            if isinstance(val, (int, float)):
                return val
            try:
                return float(val)
            except (ValueError, TypeError):
                return str(val)
        reverse = sort_order == 'desc'
        contracts = sorted(contracts, key=_sort_key, reverse=reverse)

    columns = ['合同编号', '对方名称', '合同金额', '合同日期', '商品内容', '方向', '开票状态', '已开票金额', '已收金额', '回款状态']
    csv_content = _to_csv(contracts, columns)

    log_action(f"📥 导出合同CSV: {len(contracts)} 条")
    return make_response(csv_content, 200, {
        'Content-Type': 'text/csv; charset=utf-8',
        'Content-Disposition': f'attachment; filename=合同_{datetime.now().strftime("%Y%m%d")}.csv',
    })


@app.route('/api/invoices/export')
def api_invoices_export():
    """导出发票 CSV"""
    em = get_excel()
    invoices = em.get_invoices()

    search = request.args.get('search', '').strip()
    status = request.args.get('status', '').strip()
    sort_field = request.args.get('sort', '').strip()
    sort_order = request.args.get('order', 'asc').strip()

    if search:
        invoices = [inv for inv in invoices if (
            search in str(inv.get('发票号码', '') or '')
            or search in str(inv.get('对方名称', '') or '')
        )]
    if status:
        invoices = [inv for inv in invoices if inv.get('销账标记', '') == status]

    if sort_field:
        def _sort_key(inv):
            val = inv.get(sort_field, '') or ''
            if isinstance(val, (int, float)):
                return val
            try:
                return float(val)
            except (ValueError, TypeError):
                return str(val)
        reverse = sort_order == 'desc'
        invoices = sorted(invoices, key=_sort_key, reverse=reverse)

    columns = ['发票号码', '开票日期', '对方名称', '我方角色', '发票金额', '销账标记', '关联合同编号']
    csv_content = _to_csv(invoices, columns)

    log_action(f"📥 导出发票CSV: {len(invoices)} 条")
    return make_response(csv_content, 200, {
        'Content-Type': 'text/csv; charset=utf-8',
        'Content-Disposition': f'attachment; filename=发票_{datetime.now().strftime("%Y%m%d")}.csv',
    })


@app.route('/api/products/export')
def api_products_export():
    """导出产品 CSV"""
    em = get_excel()
    products = em.get_products()

    search = request.args.get('search', '').strip()
    category = request.args.get('category', '').strip()
    sort_field = request.args.get('sort', '').strip()
    sort_order = request.args.get('order', 'asc').strip()

    if search:
        products = [p for p in products if (
            search in str(p.get('产品型号', '') or '')
            or search in str(p.get('规格', '') or '')
        )]
    if category:
        products = [p for p in products if p.get('类别', '') == category]

    if sort_field:
        def _sort_key(p):
            val = p.get(sort_field, '') or ''
            if isinstance(val, (int, float)):
                return val
            try:
                return float(val)
            except (ValueError, TypeError):
                return str(val)
        reverse = sort_order == 'desc'
        products = sorted(products, key=_sort_key, reverse=reverse)

    columns = ['产品型号', '规格', '单价', '功率(W)', '库存数量', '安全库存', '类别', '备注']
    csv_content = _to_csv(products, columns)

    log_action(f"📥 导出产品CSV: {len(products)} 条")
    return make_response(csv_content, 200, {
        'Content-Type': 'text/csv; charset=utf-8',
        'Content-Disposition': f'attachment; filename=产品_{datetime.now().strftime("%Y%m%d")}.csv',
    })


@app.route('/api/clients/export')
def api_clients_export():
    """导出客户 CSV"""
    em = get_excel()
    clients = em.get_clients()

    search = request.args.get('search', '').strip()
    sort_field = request.args.get('sort', '').strip()
    sort_order = request.args.get('order', 'asc').strip()

    if search:
        clients = [c for c in clients if (
            search in str(c.get('客户名称', '') or '')
            or search in str(c.get('联系人', '') or '')
            or search in str(c.get('电话', '') or '')
        )]

    if sort_field:
        def _sort_key(c):
            val = c.get(sort_field, '') or ''
            return str(val)
        reverse = sort_order == 'desc'
        clients = sorted(clients, key=_sort_key, reverse=reverse)

    columns = ['客户名称', '联系人', '电话', '邮箱', '地址', '备注', '创建日期']
    csv_content = _to_csv(clients, columns)

    log_action(f"📥 导出客户CSV: {len(clients)} 条")
    return make_response(csv_content, 200, {
        'Content-Type': 'text/csv; charset=utf-8',
        'Content-Disposition': f'attachment; filename=客户_{datetime.now().strftime("%Y%m%d")}.csv',
    })


@app.route('/api/invoices/unlinked')
def api_invoices_unlinked():
    """获取所有未关联合同的发票列表"""
    em = get_excel()
    invoices = em.get_invoices()
    unlinked = [
        {
            "发票号码": inv.get("发票号码", ""),
            "发票金额": inv.get("发票金额", 0),
            "开票日期": inv.get("开票日期", ""),
            "对方名称": inv.get("对方名称", ""),
        }
        for inv in invoices
        if inv.get("销账标记", "") != "已销账"
        and not inv.get("关联合同编号")
    ]
    return jsonify(unlinked)


@app.route('/api/invoices/link', methods=['POST'])
def api_invoices_link():
    """手动关联发票到合同（含更新合同开票状态）"""
    body = request.get_json()
    contract_no = body.get("合同编号", "")
    invoice_nos = body.get("发票号码", [])

    if not contract_no:
        return jsonify({'error': '缺少合同编号'}), 400
    if not invoice_nos or not isinstance(invoice_nos, list):
        return jsonify({'error': '缺少发票号码列表'}), 400

    em = get_excel()
    success_count = 0
    errors = []
    total_linked_amount = zero()
    for inv_no in invoice_nos:
        try:
            if em.update_invoice_contract(inv_no, contract_no):
                success_count += 1
                invoices = em.get_invoices()
                for inv in invoices:
                    if str(inv.get('发票号码', '')) == str(inv_no):
                        total_linked_amount += to_decimal(inv.get('发票金额', 0) or 0)
                        break
            else:
                errors.append(f"未找到发票 {inv_no}")
        except Exception as e:
            errors.append(f"{inv_no}: {str(e)}")

    if success_count > 0:
        em.update_invoice_status(contract_no, total_linked_amount)

    msg = f"成功关联 {success_count}/{len(invoice_nos)} 张发票到 {contract_no}"
    log_action(f"🔗 {msg}")
    return jsonify({'success': True, 'message': msg, 'errors': errors or None})


# ==================== 收款管理 ====================
@app.route('/api/payments', methods=['GET'])
def api_payments():
    """获取收款记录"""
    em = get_excel()
    contract_no = request.args.get('contract', '')
    return jsonify(em.get_payments(contract_no=contract_no or None))

@app.route('/api/payments', methods=['POST'])
def api_add_payment():
    """记录收款"""
    body = request.get_json()
    contract_no = body.get('合同编号', '')
    amount = body.get('收款金额', 0)
    date = body.get('收款日期', '')
    method = body.get('付款方式', '')
    remark = body.get('备注', '')

    if not contract_no or not amount:
        return jsonify({'error': '缺少合同编号或收款金额'}), 400

    em = get_excel()
    payments = em.get_payments()
    payment_no = f"SK-{datetime.now().strftime('%Y%m%d')}-{len(payments)+1:04d}"

    try:
        em.add_payment({
            '收款编号': payment_no,
            '合同编号': contract_no,
            '收款日期': date or datetime.now().strftime('%Y-%m-%d'),
            '收款金额': to_decimal(amount),
            '付款方式': method or '转账',
            '备注': remark,
        })
        log_action(f"💰 收款已录入: {contract_no} ¥{amount:,.0f} (编号:{payment_no})")
        return jsonify({'success': True, 'payment_no': payment_no})
    except ValueError as e:
        return jsonify({'error': str(e)}), 404
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/archive')
def archive_view():
    return render_template('archive.html', active_page='archive')

@app.route('/status')
def status_view():
    return render_template('status.html', active_page='status')

@app.route('/settings')
def settings_view():
    return render_template('settings.html', active_page='quotation')


# ==================== 销售报表 ====================
@app.route('/report')
def report_view():
    return render_template('report.html', active_page='report')


# ==================== 财务管理 ====================
@app.route('/finance')
def finance_page():
    """财务管理独立页面"""
    return render_template('finance.html', active_page='finance')


@app.route('/api/report')
def api_report():
    """销售报表API"""
    em = get_excel()
    try:
        data = em.get_report_data(
            start=request.args.get('start', ''),
            end=request.args.get('end', ''),
            client=request.args.get('client', ''),
            brand=request.args.get('brand', ''),
            direction=request.args.get('direction', ''),
        )
        all_contracts = em.get_contracts()
        # 客户下拉框改为从客户清单加载（避免显示已删除客户）
        clients = sorted(set(
            c.get("客户名称", "") for c in em.get_clients() if c.get("客户名称", "")
        ))
        brands = sorted(set(
            em._extract_brand(c.get("商品内容", ""))
            for c in all_contracts if c.get("商品内容", "")
        ))
        return jsonify({**data, "clients": clients, "brands": brands})
    except Exception as e:
        return jsonify({'error': str(e), 'summary': [], 'total': 0, 'clients': [], 'brands': []}), 500


@app.route('/api/report/export')
def api_report_export():
    """导出报表为Excel"""
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    from io import BytesIO

    em = get_excel()
    try:
        data = em.get_report_data(
            start=request.args.get('start', ''),
            end=request.args.get('end', ''),
            client=request.args.get('client', ''),
            brand=request.args.get('brand', ''),
            direction=request.args.get('direction', ''),
        )
    except Exception as e:
        return jsonify({'error': str(e)}), 500

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "销售报表"

    hdr_font = Font(name="微软雅黑", size=11, bold=True, color="FFFFFF")
    hdr_fill = PatternFill(start_color="1565C0", end_color="1565C0", fill_type="solid")
    hdr_align = Alignment(horizontal="center", vertical="center")
    thin_border = Border(
        left=Side(style='thin'), right=Side(style='thin'),
        top=Side(style='thin'), bottom=Side(style='thin')
    )
    money_fmt = '#,##0.00'

    headers = ["序号", "客户名称", "品牌/产品", "金额（元）", "合同数"]
    for col, h in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col, value=h)
        cell.font = hdr_font
        cell.fill = hdr_fill
        cell.alignment = hdr_align
        cell.border = thin_border

    for i, item in enumerate(data.get("summary", []), 1):
        row = i + 1
        ws.cell(row=row, column=1, value=i).border = thin_border
        ws.cell(row=row, column=2, value=item["client"]).border = thin_border
        ws.cell(row=row, column=3, value=item["brand"]).border = thin_border
        c = ws.cell(row=row, column=4, value=item["amount"])
        c.number_format = money_fmt
        c.border = thin_border
        ws.cell(row=row, column=5, value=item["count"]).border = thin_border

    total_row = len(data.get("summary", [])) + 2
    ws.cell(row=total_row, column=1, value="").border = thin_border
    ws.cell(row=total_row, column=2, value="总计").font = Font(name="微软雅黑", size=11, bold=True)
    ws.cell(row=total_row, column=2).border = thin_border
    ws.cell(row=total_row, column=3, value="").border = thin_border
    c = ws.cell(row=total_row, column=4, value=data.get("total", 0))
    c.number_format = money_fmt
    c.font = Font(name="微软雅黑", size=11, bold=True)
    c.border = thin_border
    ws.cell(row=total_row, column=5, value=sum(item["count"] for item in data.get("summary", [])))
    ws.cell(row=total_row, column=5).font = Font(name="微软雅黑", size=11, bold=True)
    ws.cell(row=total_row, column=5).border = thin_border

    widths = [8, 28, 22, 16, 10]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w

    info_row = total_row + 2
    ws.cell(row=info_row, column=1, value="筛选条件:").font = Font(name="微软雅黑", size=10, bold=True, color="64748B")
    params = [
        ("月份", f"{request.args.get('start','不限')} ~ {request.args.get('end','不限')}"),
        ("客户", request.args.get('client', '不限')),
        ("品牌", request.args.get('brand', '不限')),
        ("方向", request.args.get('direction', '不限')),
    ]
    for j, (k, v) in enumerate(params):
        ws.cell(row=info_row + 1 + j, column=1, value=k).font = Font(name="微软雅黑", size=9, color="64748B")
        ws.cell(row=info_row + 1 + j, column=2, value=v).font = Font(name="微软雅黑", size=9, color="64748B")

    output = BytesIO()
    wb.save(output)
    output.seek(0)

    log_action(f"销售报表已导出")
    return send_file(
        output,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=f'销售报表_{datetime.now().strftime("%Y%m%d_%H%M%S")}.xlsx'
    )


# ==================== 今日工作台 ====================
def _get_recent_uploads(limit=5) -> list:
    """获取最近上传的归档文件"""
    all_files = []
    for cat, dirname in [("合同", CONTRACT_ARCHIVE), ("发票", INVOICE_ARCHIVE)]:
        try:
            os.makedirs(dirname, exist_ok=True)
            for f in os.listdir(dirname):
                fp = os.path.join(dirname, f)
                if os.path.isfile(fp) and f.lower().endswith('.pdf'):
                    st = os.stat(fp)
                    size = f"{st.st_size/1024:.1f} KB" if st.st_size < 1048576 else f"{st.st_size/1048576:.1f} MB"
                    all_files.append({
                        'name': f, 'category': cat,
                        'mtime': datetime.fromtimestamp(st.st_mtime).strftime('%Y-%m-%d %H:%M'),
                        'size': size, '_mtime_ts': st.st_mtime,
                    })
        except Exception:
            pass
    all_files.sort(key=lambda x: x['_mtime_ts'], reverse=True)
    for f in all_files:
        del f['_mtime_ts']
    return all_files[:limit]


# ==================== API 路由 ====================
@app.route('/api/dashboard')
def api_dashboard():
    """Dashboard 数据"""
    try:
        em = get_excel()
        # 预加载一次数据，消除 N+1 重复查询
        contracts = em.get_contracts()
        invoices = em.get_invoices()
        s = em.get_dashboard_summary(contracts=contracts, invoices=invoices)
        chart = em.get_chart_data(contracts=contracts, invoices=invoices)
        aging = em.get_receivable_aging(contracts=contracts)
        pending_contracts = em.get_pending_invoice_contracts(contracts=contracts, limit=5)
        unlinked_invoices = em.get_unlinked_invoices(invoices=invoices, limit=5)
        recent_uploads = _get_recent_uploads(limit=5)

        return jsonify({
            **s, 'chart': chart, 'receivable_aging': aging,
            'pending_invoices': pending_contracts, 'unlinked_invoices': unlinked_invoices,
            'recent_uploads': recent_uploads, 'version': APP_VERSION,
        })
    except Exception as e:
        return jsonify({'total_receivable':0,'total_payable':0,'net':0,
                        'total_received':0,'total_unpaid':0,
                        'total_paid':0,'pending_paid':0,
                        'contract_count':0,'invoice_count':0,'pending_invoice':0,
                        'chart':{'monthly_trend':[],'pie':{'receivable':0,'payable':0,'received':0,'paid':0}},
                        'receivable_aging':{'aging_30':0,'aging_60':0,'aging_90':0,'aging_90plus':0,'total_unpaid':0},
                        'alerts':[],'pending_invoices':[],'unlinked_invoices':[],'recent_uploads':[],
                        'version':APP_VERSION})

@app.route('/api/logs')
def api_logs():
    """获取近 7 天的所有操作日志（从磁盘日志文件读取）"""
    log_lines = _read_recent_log(keyword=None, tail=500)
    return jsonify(log_lines)

@app.route('/api/process-pdf', methods=['POST'])
def api_process_pdf():
    """处理上传的 PDF 文件"""
    if 'file' not in request.files:
        return jsonify({'error': '未选择文件'}), 400
    file = request.files['file']
    if not file.filename.lower().endswith('.pdf'):
        return jsonify({'error': '仅支持PDF文件'}), 400
    safe_name = safe_filename(file.filename)
    tmp_path = os.path.join(UPLOAD_DIR, safe_name)
    file.save(tmp_path)
    try:
        text, ocr_used = extract_pdf_text(tmp_path, ocr_fallback=True)
        doc_type = detect_document_type(text)

        if doc_type == '合同':
            data = parse_contract(text)
            role, direction = determine_role(data, COMPANY_NAME)
            if role == "销售方":
                data["对方名称"] = data.get("需方名称", "")
            elif role == "购买方":
                data["对方名称"] = data.get("供方名称", "")
            else:
                data["对方名称"] = data.get("需方名称") or data.get("供方名称") or ""
            result = {
                'type': '合同', 'filename': safe_name,
                'contract_no': data.get('合同编号', ''),
                'party': data.get('对方名称', ''),
                'amount': data.get('合同金额', 0),
                'role': f"{role} ({direction})",
                'date': data.get('合同日期', ''),
                'content': data.get('商品内容', ''),
                'product_lines': data.get('产品明细', []),
                'ocr_used': ocr_used,
                '_raw': data,
            }
            log_action(f"📄 解析合同: {data.get('合同编号','?')}{' [OCR]' if ocr_used else ''}")
            return jsonify(result)

        elif doc_type == '发票':
            data = parse_invoice(text)
            buyer_name = data.get('购买方名称', '')
            seller_name = data.get('销售方名称', '')
            invoice_role = "未知"
            if COMPANY_NAME and buyer_name and COMPANY_NAME in buyer_name:
                invoice_role = "购买方"
            elif COMPANY_NAME and seller_name and COMPANY_NAME in seller_name:
                invoice_role = "销售方"
            else:
                short_names = [
                    COMPANY_NAME.replace("有限公司", "").strip(),
                    "上海穗莹", "穗莹",
                ]
                for sn in short_names:
                    if sn and sn in buyer_name:
                        invoice_role = "购买方"
                        break
                    if sn and sn in seller_name:
                        invoice_role = "销售方"
                        break
            if invoice_role == "购买方":
                party = seller_name
            elif invoice_role == "销售方":
                party = buyer_name
            else:
                party = buyer_name or seller_name
            result = {
                'type': '发票', 'filename': safe_name,
                'invoice_num': data.get('发票号码', ''),
                'date': data.get('开票日期', ''),
                'amount': data.get('发票金额', 0),
                'buyer': buyer_name, 'seller': seller_name,
                'party': party, 'invoice_role': invoice_role,
                'product_lines': data.get('商品明细', []),
                'ocr_used': ocr_used,
                '_raw': data,
            }
            log_action(f"🧾 解析发票: {data.get('发票号码','?')}{' [OCR]' if ocr_used else ''}")
            return jsonify(result)
        else:
            return jsonify({'type': '未知', 'error': '无法识别文档类型'})
    except ImportError as e:
        return jsonify({'type': '未知', 'error': str(e)})
    except Exception as e:
        return jsonify({'type': '未知', 'error': str(e)})


@app.route('/api/ocr-status')
def api_ocr_status():
    """查询OCR可用状态"""
    try:
        from ocr_engine import check_paddleocr_available
        status = check_paddleocr_available()
    except ImportError:
        status = {"available": False, "paddle": False, "paddleocr": False,
                  "pdf2image": False, "pillow": False, "error": "ocr_engine模块未导入"}
    except Exception as e:
        status = {"available": False, "error": str(e)}
    return jsonify(status)


# ==================== 财务管理 API ====================
@app.route('/api/invoices/mark-written-off', methods=['POST'])
def api_mark_written_off():
    """人工确认入账 — 将发票标记为已销账"""
    body = request.get_json()
    if not body or not isinstance(body, dict):
        return jsonify({'error': '请求数据格式错误'}), 400
    invoice_no = body.get('invoice_no', '')
    if not invoice_no:
        return jsonify({'error': '发票号码不能为空'}), 400
    em = get_excel()
    inv = em.get_invoice_by_no(invoice_no)
    if not inv:
        return jsonify({'error': f'未找到发票 {invoice_no}'}), 404
    if inv.get('销账标记') == '已销账':
        return jsonify({'error': '该发票已确认入账'}), 400
    em.update_invoice_write_off(invoice_no, '已销账')
    log_action(f"💰 人工确认入账: 发票 #{invoice_no} ¥{float(inv.get('发票金额',0)):,.0f}")
    return jsonify({'success': True, 'message': f'发票 {invoice_no} 已确认入账'})


@app.route('/api/invoices/unmark-written-off', methods=['POST'])
def api_unmark_written_off():
    """撤销入账 — 将发票从已销账恢复为未销账"""
    body = request.get_json()
    if not body or not isinstance(body, dict):
        return jsonify({'error': '请求数据格式错误'}), 400
    invoice_no = body.get('invoice_no', '')
    if not invoice_no:
        return jsonify({'error': '发票号码不能为空'}), 400
    em = get_excel()
    inv = em.get_invoice_by_no(invoice_no)
    if not inv:
        return jsonify({'error': f'未找到发票 {invoice_no}'}), 404
    if inv.get('销账标记') != '已销账':
        return jsonify({'error': '该发票尚未确认入账，无法撤销'}), 400
    em.update_invoice_write_off(invoice_no, '未销账')
    log_action(f"↩️ 撤销入账: 发票 #{invoice_no} ¥{float(inv.get('发票金额',0)):,.0f}")
    return jsonify({'success': True, 'message': f'发票 {invoice_no} 已撤销入账'})


@app.route('/api/finance/log')
def api_finance_log():
    """最近入账操作日志（从近7天磁盘日志中提取含"入账"的行）"""
    lines = _read_recent_log(keyword='入账', tail=20)
    return jsonify(lines)


@app.route('/api/confirm-entry', methods=['POST'])
def api_confirm_entry():
    """确认录入（合同或发票）"""
    body = request.get_json()
    orig_filename = body.get('filename', '')
    doc_type = body.get('type', '')
    edited = body.get('fields', {})

    try:
        em = get_excel()

        if doc_type == '合同':
            raw = body.get('data', {}).get('_raw', {})
            role_str = body.get('data', {}).get('role', '')
            if not role_str and edited.get('role'):
                role_str = edited.get('role', '')
            role_match = re.search(r'^(\S+)\s*\((\S+)\)', role_str)
            role = role_match.group(1) if role_match else '未知'
            direction = role_match.group(2) if role_match else '未知'

            safe_fname = safe_filename(orig_filename)
            contract_data = {
                '合同编号': edited.get('contract_no', raw.get('合同编号', '')),
                '文件路径': safe_fname,
                '对方名称': edited.get('party', raw.get('对方名称', '')),
                '合同金额': edited.get('amount', raw.get('合同金额', 0)),
                '合同日期': edited.get('date', raw.get('合同日期', '')),
                '商品内容': edited.get('content', raw.get('商品内容', '')),
                '我方角色': role,
                '方向': direction,
            }
            em.add_contract(contract_data)
            log_action(f"📋 合同已录入: {contract_data['对方名称']} ¥{float(contract_data['合同金额']):,.0f}")
            archive_category = '合同'

        elif doc_type == '发票':
            raw = body.get('data', {}).get('_raw', {})
            buyer_name = edited.get('buyer', raw.get('购买方名称', ''))
            seller_name = edited.get('seller', raw.get('销售方名称', ''))

            invoice_role = "未知"
            if COMPANY_NAME and buyer_name and COMPANY_NAME in buyer_name:
                invoice_role = "购买方"
            elif COMPANY_NAME and seller_name and COMPANY_NAME in seller_name:
                invoice_role = "销售方"
            else:
                short_names = [
                    COMPANY_NAME.replace("有限公司", "").strip(),
                    "上海穗莹", "穗莹",
                ]
                for sn in short_names:
                    if sn and sn in buyer_name:
                        invoice_role = "购买方"
                        break
                    if sn and sn in seller_name:
                        invoice_role = "销售方"
                        break

            if invoice_role == "购买方":
                party = seller_name
            elif invoice_role == "销售方":
                party = buyer_name
            else:
                party = buyer_name or seller_name

            safe_fname = safe_filename(orig_filename)
            invoice_data = {
                '发票号码': edited.get('invoice_num', raw.get('发票号码', '')),
                '文件路径': safe_fname,
                '开票日期': edited.get('date', raw.get('开票日期', '')),
                '发票金额': edited.get('amount', raw.get('发票金额', 0)),
                '对方名称': party,
                '我方角色': invoice_role,
            }

            match_name = party
            match_amount = edited.get('amount', raw.get('发票金额', 0))
            matched = em.match_contract(match_name, match_amount)
            if matched:
                invoice_data['关联合同编号'] = matched.get('合同编号', '')
                invoice_data['销账标记'] = '已销账'
                em.update_invoice_status(matched['合同编号'], match_amount)
                log_action(f"🧾 发票已匹配: {matched.get('合同编号','?')}")
            else:
                invoice_data['销账标记'] = '未销账'

            em.add_invoice(invoice_data)
            log_action(f"🧾 发票已录入: {invoice_data.get('发票号码','?')} ¥{float(invoice_data['发票金额']):,.0f}")
            archive_category = '发票'
        else:
            return jsonify({'error': '未知文档类型'}), 400

        _archive_temp_file(orig_filename, archive_category)
        return jsonify({'success': True, 'message': f'{archive_category}已录入并归档'})

    except Exception as e:
        return jsonify({'error': str(e)}), 500


def _archive_temp_file(filename, category):
    """将上传目录的临时文件归档到对应目录"""
    if not filename:
        return
    safe_name = safe_filename(filename)
    src = os.path.join(UPLOAD_DIR, safe_name)
    dst_dir = CONTRACT_ARCHIVE if category == '合同' else INVOICE_ARCHIVE
    os.makedirs(dst_dir, exist_ok=True)
    dst = os.path.join(dst_dir, safe_name)
    try:
        shutil.copy2(src, dst)
        log_action(f"📂 已归档: {safe_name} → {category}")
    except Exception:
        pass
    try:
        os.remove(src)
    except Exception:
        pass


@app.route('/api/products', methods=['GET', 'POST'])
def api_products():
    """获取/保存产品列表"""
    em = get_excel()
    if request.method == 'GET':
        try:
            products = em.get_products()
            category = request.args.get('category', '').strip()
            if category:
                products = [p for p in products if p.get('类别', '') == category]
            return jsonify(products)
        except Exception as e:
            return jsonify([])
    # POST: 保存产品
    body = request.get_json()
    products = body.get('products', [])
    if not products:
        return jsonify({'error': '产品列表为空'}), 400
    try:
        em.replace_all_products(products)
        log_action(f"📋 产品表已更新: {len(products)} 款产品")
        return jsonify({'success': True, 'count': len(products)})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ==================== 客户管理 API ====================
@app.route('/api/clients', methods=['GET', 'POST'])
def api_clients():
    """获取/新增客户"""
    em = get_excel()
    if request.method == 'GET':
        try:
            return jsonify(em.get_clients())
        except Exception as e:
            return jsonify([])
    data = request.get_json()
    if not data or not data.get('客户名称'):
        return jsonify({'error': '客户名称不能为空'}), 400
    try:
        em.add_client(data)
        log_action(f"👤 新增客户: {data['客户名称']}")
        return jsonify({'success': True, 'message': f"客户 {data['客户名称']} 已创建"})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/clients/update', methods=['POST'])
def api_client_update():
    """更新客户信息"""
    data = request.get_json()
    orig_name = data.get('原客户名称', '')
    if not orig_name:
        return jsonify({'error': '缺少原客户名称'}), 400
    em = get_excel()
    update_data = {k: v for k, v in data.items() if k != '原客户名称'}
    try:
        if em.update_client(orig_name, update_data):
            log_action(f"👤 更新客户: {orig_name} → {update_data.get('客户名称', orig_name)}")
            return jsonify({'success': True})
        else:
            return jsonify({'error': f'未找到客户: {orig_name}'}), 404
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/clients/delete', methods=['POST'])
def api_client_delete():
    """删除客户"""
    name = request.get_json().get('客户名称', '')
    if not name:
        return jsonify({'error': '缺少客户名称'}), 400
    em = get_excel()
    try:
        em.delete_client(name)
        log_action(f"👤 已删除客户: {name}")
        return jsonify({'success': True})
    except ValueError as e:
        return jsonify({'error': str(e)}), 404
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/preview-quotation', methods=['POST'])
def api_preview_quotation():
    """报价单预览"""
    text = request.get_json().get('text', '')
    if not text:
        return jsonify({'error': '请输入需求'}), 400
    try:
        em = get_excel()
        products = em.get_products()
        gen = ReportGenerator(products)
        req = gen.parse_requirement(text)
        return jsonify(req)
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/generate-quotation', methods=['POST'])
def api_generate_quotation():
    """生成报价单 PDF"""
    req = request.get_json()
    try:
        em = get_excel()
        products = em.get_products()
        gen = ReportGenerator(products)
        os.makedirs(QUOTATION_DIR, exist_ok=True)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f"报价单_{req.get('客户名称','客户')}_{timestamp}.pdf"
        output_path = os.path.join(QUOTATION_DIR, filename)
        gen.generate(req, output_path)
        log_action(f"📝 报价单已生成: {filename}")
        return jsonify({'success': True, 'filename': filename})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/download/<filename>')
def download_file(filename):
    return _safe_serve(QUOTATION_DIR, filename, as_attachment=True)

@app.route('/preview-pdf/<filename>')
def preview_pdf(filename):
    return _safe_serve(QUOTATION_DIR, filename)

@app.route('/temp-preview/<filename>')
def temp_preview(filename):
    """预览刚上传的临时PDF"""
    return _safe_serve(UPLOAD_DIR, filename)

@app.route('/archive-preview/<category>/<filename>')
def archive_preview(category, filename):
    if category == '合同':
        # 优先查归档目录，未归档则降级到生成目录
        dirname = CONTRACT_ARCHIVE
        if not os.path.isfile(os.path.join(dirname, filename)):
            dirname = CONTRACT_DIR
    else:
        dirname = INVOICE_ARCHIVE
    return _safe_serve(dirname, filename)

@app.route('/archive-download/<category>/<filename>')
def archive_download(category, filename):
    dirname = CONTRACT_ARCHIVE if category == '合同' else INVOICE_ARCHIVE
    return _safe_serve(dirname, filename, as_attachment=True)


@app.route('/api/quotation-history')
def api_quotation_history():
    """历史报价单列表"""
    try:
        os.makedirs(QUOTATION_DIR, exist_ok=True)
        files = sorted(
            [f for f in os.listdir(QUOTATION_DIR) if f.endswith('.pdf')],
            reverse=True
        )[:20]
        return jsonify(files)
    except Exception:
        return jsonify([])


@app.route('/api/status')
def api_status():
    """系统状态 JSON 接口"""
    db_path = get_db_path()
    info = {
        'version': APP_VERSION,
        'company': COMPANY_NAME,
        'database': db_path,
        'database_exists': os.path.exists(db_path),
        'excel': EXCEL_PATH,  # deprecated — kept for backward compat
        'excel_exists': os.path.exists(EXCEL_PATH),  # deprecated
        'quotation_dir': QUOTATION_DIR,
        'archive_dir': ARCHIVE_DIR,
        'upload_dir': UPLOAD_DIR,
    }
    try:
        dm = get_excel()
        s = dm.get_dashboard_summary()
        info['dashboard'] = s
    except Exception as e:
        info['dashboard_error'] = str(e)
    return jsonify(info)


@app.route('/api/settings', methods=['GET', 'POST'])
def api_settings():
    """读取/修改配置"""
    if request.method == 'GET':
        return jsonify({
            'company_name': COMPANY_NAME,
            'default_freight': DEFAULT_FREIGHT,
            'battery_config': BATTERY_CONFIG,
        })
    body = request.get_json()
    changes = []
    if 'default_freight' in body:
        import config as cfg
        cfg.DEFAULT_FREIGHT = body['default_freight']
        changes.append('运费')
    if 'battery_config' in body:
        import config as cfg
        cfg.BATTERY_CONFIG.update(body['battery_config'])
        changes.append('电池配置')
    log_action(f"⚙️ 配置已更新: {', '.join(changes) if changes else '无变更'}")
    return jsonify({'success': True, 'changes': changes})


@app.route('/api/quotation-delete', methods=['POST'])
def api_quotation_delete():
    """删除报价单"""
    filename = request.get_json().get('filename', '')
    filepath = os.path.join(QUOTATION_DIR, filename)
    if os.path.exists(filepath):
        try:
            os.remove(filepath)
            log_action(f"🗑️已删报价单:{filename}")
            return jsonify({'success':True})
        except Exception as e:
            return jsonify({'error':str(e)}),500
    return jsonify({'error':'文件不存在'}),404


# ==================== 客户对账单 ====================
@app.route('/api/reconciliation')
def api_reconciliation():
    """生成客户对账单PDF"""
    client_name = request.args.get('client', '').strip()
    if not client_name:
        return jsonify({'error': '缺少 client 参数'}), 400
    try:
        em = get_excel()
        gen = ReconciliationGenerator(em)
        os.makedirs(RECONCILIATION_DIR, exist_ok=True)
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        safe_name = re.sub(r'[\\/:*?"<>|]', '_', client_name)
        filename = f"对账单_{safe_name}_{timestamp}.pdf"
        output_path = os.path.join(RECONCILIATION_DIR, filename)
        gen.generate(client_name, output_path)
        log_action(f"📊 对账单已生成: {filename}")
        return jsonify({'success': True, 'filename': filename})
    except ValueError as e:
        return jsonify({'error': str(e)}), 404
    except Exception as e:
        return jsonify({'error': f'生成失败: {str(e)}'}), 500


@app.route('/reconciliation-preview/<filename>')
def reconciliation_preview(filename):
    return _safe_serve(RECONCILIATION_DIR, filename)

@app.route('/reconciliation-download/<filename>')
def reconciliation_download(filename):
    return _safe_serve(RECONCILIATION_DIR, filename, as_attachment=True)

@app.route('/api/reconciliation-list')
def api_reconciliation_list():
    try:
        os.makedirs(RECONCILIATION_DIR, exist_ok=True)
        files = sorted(
            [f for f in os.listdir(RECONCILIATION_DIR) if f.endswith('.pdf')],
            reverse=True
        )[:50]
        return jsonify(files)
    except Exception:
        return jsonify([])

@app.route('/api/reconciliation-delete', methods=['POST'])
def api_reconciliation_delete():
    filename = request.get_json().get('filename', '')
    filepath = os.path.join(RECONCILIATION_DIR, filename)
    if os.path.exists(filepath):
        try:
            os.remove(filepath)
            log_action(f"🗑️ 已删对账单: {filename}")
            return jsonify({'success': True})
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    return jsonify({'error': '文件不存在'}), 404


# ==================== 合同生成 ====================

@app.route('/api/contract-number')
def api_contract_number():
    """获取下一个可用合同编号（用于前端自动填充）"""
    contract_no = ContractGenerator.generate_contract_no()
    return jsonify({'contract_no': contract_no})


@app.route('/api/generate-contract', methods=['POST'])
def api_generate_contract():
    """生成合同PDF

    接收前端提交的合同数据，生成标准合同PDF并保存到CONTRACT_DIR。
    自动获取合同编号（如果未提供）。
    """
    body = request.get_json()
    if not body:
        return jsonify({'error': '请求体为空'}), 400

    try:
        em = get_excel()
        gen = ContractGenerator()
        os.makedirs(CONTRACT_DIR, exist_ok=True)

        contract_no = body.get('合同编号', '')
        if not contract_no:
            contract_no = gen.generate_contract_no()

        # 构建合同数据
        contract_data = {
            '合同编号': contract_no,
            '对方名称': body.get('对方名称', ''),
            '我方角色': body.get('我方角色', '销售方'),
            '方向': body.get('方向', '应收'),
            '合同金额': float(body.get('合同金额', 0) or 0),
            '合同日期': body.get('合同日期', datetime.now().strftime('%Y-%m-%d')),
            '商品内容': body.get('商品内容', ''),
            '产品列表': body.get('产品列表', []),
            '运费': float(body.get('运费', 0) or 0),
            '安装费': float(body.get('安装费', 0) or 0),
            '交货地址': body.get('交货地址', ''),
            '备注': body.get('备注', ''),
        }

        safe_no = re.sub(r'[\\/:*?"<>|]', '_', contract_no)
        filename = f"合同_{safe_no}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
        output_path = os.path.join(CONTRACT_DIR, filename)
        gen.generate(contract_data, output_path)

        # 自动保存到数据库
        db_data = {
            '合同编号': contract_no,
            '文件路径': safe_filename(filename),
            '对方名称': body.get('对方名称', ''),
            '合同金额': contract_data['合同金额'],
            '合同日期': contract_data['合同日期'],
            '商品内容': body.get('商品内容', ''),
            '我方角色': body.get('我方角色', '销售方'),
            '方向': body.get('方向', '应收'),
            '交货地址': contract_data['交货地址'],
        }
        em.add_contract(db_data)

        log_action(f"📋 合同已生成: {contract_no} ¥{contract_data['合同金额']:,.0f}")
        return jsonify({
            'success': True,
            'contract_no': contract_no,
            'filename': filename,
        })

    except Exception as e:
        return jsonify({'error': f'合同生成失败: {str(e)}'}), 500


@app.route('/contract-preview/<filename>')
def contract_preview(filename):
    """合同PDF预览"""
    return _safe_serve(CONTRACT_DIR, filename)


@app.route('/contract-download/<filename>')
def contract_download(filename):
    """合同PDF下载"""
    return _safe_serve(CONTRACT_DIR, filename, as_attachment=True)


@app.route('/api/contract-list')
def api_contract_list():
    """已生成合同列表"""
    try:
        os.makedirs(CONTRACT_DIR, exist_ok=True)
        files = sorted(
            [f for f in os.listdir(CONTRACT_DIR) if f.endswith('.pdf')],
            reverse=True
        )[:50]
        return jsonify(files)
    except Exception:
        return jsonify([])


@app.route('/api/contract-delete', methods=['POST'])
def api_contract_delete():
    """删除已生成的合同PDF"""
    filename = request.get_json().get('filename', '')
    filepath = os.path.join(CONTRACT_DIR, filename)
    if os.path.exists(filepath):
        try:
            os.remove(filepath)
            log_action(f"🗑️ 已删合同: {filename}")
            return jsonify({'success': True})
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    return jsonify({'error': '文件不存在'}), 404


            # ==================== 归档管理 ====================
@app.route('/api/archive-list')
def api_archive_list():
    result = {}
    for cat, dirname in [("合同", CONTRACT_ARCHIVE), ("发票", INVOICE_ARCHIVE)]:
        files = []
        try:
            os.makedirs(dirname, exist_ok=True)
            for f in sorted(os.listdir(dirname), reverse=True):
                fp = os.path.join(dirname, f)
                if os.path.isfile(fp) and f.lower().endswith('.pdf'):
                    st = os.stat(fp)
                    size = f"{st.st_size/1024:.1f} KB" if st.st_size < 1048576 else f"{st.st_size/1048576:.1f} MB"
                    files.append({
                        'name': f, 'size': size,
                        'mtime': datetime.fromtimestamp(st.st_mtime).strftime('%Y-%m-%d %H:%M'),
                    })
        except Exception:
            pass
        result[cat] = files
    return jsonify(result)


@app.route('/api/archive-delete', methods=['POST'])
def api_archive_delete():
    """删除归档文件（同时删数据库记录）"""
    body = request.get_json()
    category = body.get('type', '')
    filename = body.get('filename', '')
    dirname = CONTRACT_ARCHIVE if category == '合同' else INVOICE_ARCHIVE
    filepath = os.path.join(dirname, filename)
    try:
        if os.path.exists(filepath):
            os.remove(filepath)
        em = get_excel()
        if category == '合同':
            contracts = em.get_contracts()
            for c in contracts:
                if c.get('文件路径','') == filename:
                    em.delete_contract(c['合同编号'])
                    break
        else:
            invoices = em.get_invoices()
            for inv in invoices:
                if inv.get('文件路径','') == filename:
                    em.delete_invoice(inv['发票号码'])
                    break
        log_action(f"🗑️ 归档已删: {filename}")
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ==================== 数据导入 ====================
@app.route('/api/data/import-excel', methods=['POST'])
def api_data_import_excel():
    """批量导入Excel文件数据（合同/发票/产品/客户）

    支持上传 .xlsx 文件，自动识别 Sheet 并导入对应表。
    保留原有数据，跳过重复记录。
    """
    if 'file' not in request.files:
        return jsonify({'error': '未选择文件'}), 400

    file = request.files['file']
    if not file.filename.lower().endswith('.xlsx'):
        return jsonify({'error': '仅支持 .xlsx 文件'}), 400

    import openpyxl

    tmp_path = os.path.join(UPLOAD_DIR, f"_import_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx")
    file.save(tmp_path)

    try:
        wb = openpyxl.load_workbook(tmp_path, data_only=True)
        em = get_excel()
        results = {"contracts": 0, "invoices": 0, "products": 0, "clients": 0}

        for sname in wb.sheetnames:
            ws = wb[sname]
            headers = [str(ws.cell(row=1, column=c).value or "") for c in range(1, ws.max_column + 1)]

            if "合同编号" in headers:
                for row in range(2, ws.max_row + 1):
                    no = ws.cell(row=row, column=headers.index("合同编号") + 1).value
                    if not no:
                        continue
                    data = {}
                    for h in CONTRACT_COLUMNS:
                        if h in headers:
                            data[h] = ws.cell(row=row, column=headers.index(h) + 1).value
                    try:
                        em.add_contract(data)
                        results["contracts"] += 1
                    except Exception:
                        pass

            elif "发票号码" in headers:
                for row in range(2, ws.max_row + 1):
                    no = ws.cell(row=row, column=headers.index("发票号码") + 1).value
                    if not no:
                        continue
                    data = {}
                    for h in INVOICE_COLUMNS:
                        if h in headers:
                            data[h] = ws.cell(row=row, column=headers.index(h) + 1).value
                    try:
                        em.add_invoice(data)
                        results["invoices"] += 1
                    except Exception:
                        pass

            elif "产品型号" in headers:
                new_products = []
                for row in range(2, ws.max_row + 1):
                    model = ws.cell(row=row, column=headers.index("产品型号") + 1).value
                    if not model:
                        continue
                    data = {}
                    for h in PRODUCT_COLUMNS:
                        if h in headers:
                            data[h] = ws.cell(row=row, column=headers.index(h) + 1).value
                    new_products.append(data)
                if new_products:
                    try:
                        existing = em.get_products()
                        merged = existing + new_products
                        em.replace_all_products(merged)
                        results["products"] = len(new_products)
                    except Exception:
                        pass

            elif "客户名称" in headers:
                for row in range(2, ws.max_row + 1):
                    name = ws.cell(row=row, column=headers.index("客户名称") + 1).value
                    if not name:
                        continue
                    data = {}
                    for h in CLIENT_COLUMNS:
                        if h in headers:
                            data[h] = ws.cell(row=row, column=headers.index(h) + 1).value
                    try:
                        em.add_client(data)
                        results["clients"] += 1
                    except Exception:
                        pass

        wb.close()
        log_action(f"📥 Excel导入完成: {results}")
        return jsonify({"success": True, "results": results,
                        "message": f"导入完成：合同{results['contracts']}条 / 发票{results['invoices']}条 / 产品{results['products']}条 / 客户{results['clients']}条"})
    except Exception as e:
        return jsonify({"error": f"导入失败: {str(e)}"}), 500
    finally:
        try:
            os.remove(tmp_path)
        except Exception:
            pass


# ==================== 启动 ====================
def _init_products_if_empty():
    """如果产品表为空，初始化默认产品数据"""
    em = get_excel()
    products = em.get_products()
    if not products and DEFAULT_PRODUCTS:
        em.replace_all_products(DEFAULT_PRODUCTS)
        log_action(f"📋 已初始化 {len(DEFAULT_PRODUCTS)} 款默认产品")


if __name__ == '__main__':
    app.config['TEMPLATES_AUTO_RELOAD'] = True
    log_action(f"🚀 {COMPANY_NAME} UPS销售管理 Web 服务启动")

    # 确保目录存在
    for d in [ARCHIVE_DIR, QUOTATION_DIR, RECONCILIATION_DIR, CONTRACT_DIR, LOG_DIR, BACKUP_DIR]:
        os.makedirs(d, exist_ok=True)

    # 如果产品表为空，初始化默认产品
    _init_products_if_empty()

    print(f"\n{'='*50}")
    print(f"  {COMPANY_NAME} — UPS销售管理系统")
    print(f"  {'='*50}")
    print(f"  ⚡ Waitress 服务器（4工作线程）")
    print(f"  {'='*50}")
    print(f"  📊 Dashboard: http://localhost:5050")
    print(f"  📄 文件处理: http://localhost:5050/upload")
    print(f"  📝 报价单: http://localhost:5050/quotation")
    print(f"  👥 支持 4 用户并发")
    print(f"  {'='*50}")
    print()

    if waitress:
        # 使用 Waitress 生产级WSGI服务器，4线程支持并发访问
        waitress.serve(app, host='0.0.0.0', port=5050, threads=4)
    else:
        app.run(host='0.0.0.0', port=5050, debug=False)
