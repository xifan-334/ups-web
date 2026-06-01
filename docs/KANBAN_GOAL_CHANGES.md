# ups-web Kanban Goal 模式优化变更记录

> **执行方式**: Hermes Kanban + Goal 模式（6个任务，自动循环打磨）  
> **执行时间**: 2026-06-01 00:21 ~ 00:30  
> **执行者**: `coder` 档案 (DeepSeek V4 Flash)  
> **审查方式**: Goal 模式自动 Judge 检查  
> **涉及文件**: 6个文件（app.py, database.py, 4个模板）

---

## 目录

1. [修复 #1: 合同PDF预览404 — archive_preview 路由降级](#1-修复-1)
2. [修复 #2: Modal弹窗暗屏 — contractModal 移至 modals 块](#2-修复-2)
3. [修复 #3: 数据查看页卡加载 — loadAll() Promise.all](#3-修复-3)
4. [修复 #4: 报价单产品自动下拉 — 移除 scrollIntoView](#4-修复-4)
5. [优化 #5: 报价+合同合并为统一工作台 — 页底双按钮](#5-优化-5)
6. [优化 #6: 工作台N+1查询瓶颈 — get_contracts 内存映射](#6-优化-6)

---

## 1. 修复 #1

### 问题
合同PDF预览404：生成的合同PDF保存在 `CONTRACT_DIR`（`backend/合同/`），但预览接口 `/archive-preview/合同/xxx.pdf` 只在 `CONTRACT_ARCHIVE`（`backend/归档/合同/`）中查找。未归档的合同PDF无法预览。

### 文件
`app.py` 第 1127-1136 行

### 原代码
```python
@app.route('/archive-preview/<category>/<filename>')
def archive_preview(category, filename):
    dirname = CONTRACT_ARCHIVE if category == '合同' else INVOICE_ARCHIVE
    return _safe_serve(dirname, filename)
```

### 新代码
```python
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
```

### 变更说明
- 合同类别：优先检查 `CONTRACT_ARCHIVE` 是否存在目标文件，不存在则降级到 `CONTRACT_DIR`
- 发票类别：行为不变，始终查 `INVOICE_ARCHIVE`
- 无新增依赖，使用标准库 `os.path.isfile()`

---

## 2. 修复 #2

### 问题
合同生成/预览 Modal 弹窗打开后屏幕变暗无法操作。原因：`contractModal` 的 HTML 嵌套在 `{% block content %}` 内部（即 `<main>` 容器内），Bootstrap 5 在 `<body>` 根节点追加 `.modal-backdrop` 遮罩层时，由于层叠上下文（Stacking Context）冲突，遮罩层遮挡了模态框。

### 涉及文件
- `templates/contract.html`
- `templates/data.html`
- `templates/quote_contract.html`
- `templates/base.html`（已有 `{% block modals %}` 槽位，无需修改）

### 原代码（以 contract.html 为例）

contractModal 嵌套在 `{% block content %}` 内部：
```html
{% block content %}
<div class="container-fluid">
    <div class="row">
        <main class="col-md-10">
            <!-- ... 页面内容 ... -->

            <!-- ❌ contractModal 在这里，被 main 包裹 -->
            <div class="modal fade" id="contractModal" tabindex="-1" aria-hidden="true">
                <div class="modal-dialog modal-lg modal-dialog-scrollable">
                    <div class="modal-content">
                        ...
                    </div>
                </div>
            </div>
        </main>
    </div>
</div>
{% endblock %}
```

### 新代码（以 contract.html 为例）

contractModal 移至文件末尾的 `{% block modals %}` 中：
```html
{% block content %}
<div class="container-fluid">
    <div class="row">
        <main class="col-md-10">
            <!-- ... 页面内容 ... -->
            <!-- Modal 已移除 -->
        </main>
    </div>
</div>
{% endblock %}

{% block modals %}
<!-- 合同生成弹窗 — 挂载在 body 根节点，避免层叠上下文冲突 -->
<div class="modal fade" id="contractModal" tabindex="-1" aria-hidden="true">
    <div class="modal-dialog modal-lg modal-dialog-scrollable">
        <div class="modal-content">
            ...
        </div>
    </div>
</div>
{% endblock %}
```

### 变更说明
- **contract.html** (第77行): contractModal 从 `{% block content %}` 移至 `{% block modals %}`
- **data.html** (第112行): 同上
- **quote_contract.html** (第265行): 同上
- **base.html** (第867行): 已有 `{% block modals %}{% endblock %}` 在 `</body>` 前的正确位置，无需修改
- Modal 的 HTML 结构、ID、所有 JS 引用均保持不变
- `showModal()` / `hideModal()` 等 JS 函数无需修改

---

## 3. 修复 #3

### 问题
数据查看页面（Dashboard 数据 Tab）一直显示"加载中..."。`loadAll()` 函数通过多个独立的 `fetcher()` 异步拉取数据，但每个 fetcher 的回调中没有在所有数据加载完成后触发 `renderCurrentTab()` 渲染表格。

### 文件
`templates/data.html` 第 237-286 行

### 原代码
```javascript
function loadAll() {
    const t = 8000;
    const fetcher = (url, cb) => {
        const ctrl = new AbortController();
        const timer = setTimeout(() => ctrl.abort(), t);
        return fetch(url, {signal: ctrl.signal})
            .then(r => r.json()).catch(() => null).then(d => {
                clearTimeout(timer);
                if (cb) cb(Array.isArray(d) ? d : []);
            });
    };

    fetcher('/api/contracts', (d) => { allData.contracts = d; document.getElementById('count-contracts').textContent = d.length; });
    fetcher('/api/invoices', (d) => { allData.invoices = d; document.getElementById('count-invoices').textContent = d.length; });
    fetcher('/api/products', (d) => {
        // ... 产品数据处理 & 计数更新 ...
    });
    fetcher('/api/clients', (d) => { allData.clients = d; document.getElementById('count-clients').textContent = d.length; });
    fetcher('/api/contract-list', (d) => { allData.generatedContracts = d; });
    // ❌ 没有调用 renderCurrentTab()！表格永远停留在 loading 状态
}
```

### 新代码
```javascript
function loadAll() {
    const t = 8000;
    const fetcher = (url, cb) => {
        const ctrl = new AbortController();
        const timer = setTimeout(() => ctrl.abort(), t);
        return fetch(url, {signal: ctrl.signal})
            .then(r => r.json())
            .catch(() => null)
            .then(d => {
                clearTimeout(timer);
                const res = Array.isArray(d) ? d : [];
                if (cb) cb(res);
                return res;
            });
    };

    Promise.all([
        fetcher('/api/contracts', (d) => { allData.contracts = d; document.getElementById('count-contracts').textContent = d.length; }),
        fetcher('/api/invoices', (d) => { allData.invoices = d; document.getElementById('count-invoices').textContent = d.length; }),
        fetcher('/api/products', (d) => {
            allData.products = d;
            if (d.length && !d[0]['类别']) {
                d.forEach(p => {
                    if (!p['类别']) {
                        const model = p['产品型号'] || '';
                        if ((p['功率(W)']||0) > 0) p['类别'] = 'UPS主机';
                        else if (model.match(/^A\\d+电池柜$/)) p['类别'] = '电池柜';
                        else p['类别'] = '蓄电池';
                    }
                });
            }
            document.getElementById('count-ups').textContent = d.filter(p => p['类别']==='UPS主机').length;
            document.getElementById('count-bat').textContent = d.filter(p => p['类别']==='蓄电池').length;
            document.getElementById('count-cabinet').textContent = d.filter(p => p['类别']==='电池柜').length;
        }),
        fetcher('/api/clients', (d) => { allData.clients = d; document.getElementById('count-clients').textContent = d.length; }),
        fetcher('/api/contract-list', (d) => { allData.generatedContracts = d; })
    ]).then(() => {
        renderCurrentTab();  // ✅ 所有数据加载完成后统一渲染
    });
}
```

### 变更说明
- `fetcher` 内部回调改为接收 `Array.isArray(d) ? d : []` 处理后的数据（原先是 `cb(Array.isArray(d) ? d : [])` 直接传给回调）
- `fetcher` 现在 `return res` 使 Promise 链能传递数据
- 5 个独立的 `fetcher()` 调用改为 `Promise.all([...])` 包裹
- `.then(() => renderCurrentTab())` 确保所有 5 个接口返回后才渲染表格
- 逻辑等价性：`allData.xxx = d` 赋值在 `.then()` 之前通过回调完成，`renderCurrentTab()` 读取的是已更新后的数据

---

## 4. 修复 #4

### 问题
报价单页面连续点选多个产品时，每次添加都会触发 `scrollIntoView({behavior:'smooth'})` 将页面自动下拉，产品选择网格被滚出视口，体验极差。

### 涉及文件
- `templates/quotation.html` 第 526 行（原 addToTable 中）
- `templates/quote_contract.html` 第 591 行（原 addToTable 中）

### quotation.html — 原代码（addToTable 函数末尾）
```javascript
    tr.innerHTML = `...`;
    tbody.appendChild(tr);
    tr.scrollIntoView({block: 'nearest', behavior: 'smooth'});  // ❌ 导致自动下拉

    if (cardEl) { ... }
    recalcAll();
```

### quotation.html — 新代码
```javascript
    tr.innerHTML = `...`;
    tbody.appendChild(tr);
    // 卡片点击反馈动画
    if (cardEl) { ... }
    recalcAll();
```

### quote_contract.html — 原代码（addToTable 函数末尾）
```javascript
    tr.innerHTML = '...';
    tbody.appendChild(tr);
    if (cardEl) { ... }
    recalcAll();
```
> 注：quote_contract.html 中原来 scrollIntoView 在 `tbody.appendChild(tr);` 后，经合并重组后已不存在。

### quote_contract.html — 新代码（第 590-593 行）
```javascript
    tbody.appendChild(tr);
    if (cardEl) { cardEl.style.transform='scale(0.95)'; cardEl.style.borderColor='#28a745'; cardEl.style.boxShadow='0 0 0 3px rgba(40,167,69,.25)'; setTimeout(()=>{cardEl.style.transform='';cardEl.style.borderColor='';cardEl.style.boxShadow='';},350); }
    recalcAll();
```

### 变更说明
- 仅移除 `addToTable()` 函数中的 `tr.scrollIntoView(...)` 行
- **保留**了其他 scrollIntoView 调用：
  - 键盘导航（ArrowDown/ArrowUp）中的 `items[idx].scrollIntoView({block:'nearest'})` — 不影响体验
  - PDF 预览后的 `document.getElementById('pdfPreview').scrollIntoView({behavior:'smooth'})` — 这是合理滚动

---

## 5. 优化 #5

### 问题
报价单生成和合同生成原本分散在不同页面/Tab 中，用户需要重复填写产品清单。合并后可在统一工作台中一次填写，自由选择生成报价单或合同。

### 文件
`templates/quote_contract.html`（整个文件重构，从 ~800 行增长到 1313 行）

### 核心变更

#### 5.1 页面标题和导航
```html
<!-- 原 -->
{% block title %}报价单 — 穗莹科技 UPS 管理{% endblock %}
<!-- 新 -->
{% block title %}报价与合同 — 穗莹科技 UPS 管理{% endblock %}
{% set active_page = 'quote_contract' %}
```

#### 5.2 页面结构：移除 Tab，统一工作台
```
原结构：Tab 切换（报价单 Tab / 合同 Tab）
         ├── 报价单 Tab: 产品选择 + 明细表 + 生成按钮
         └── 合同 Tab: 合同表单

新结构：统一产品选型工作台
         ├── 产品选择器
         ├── 统一明细表
         ├── 电池配置
         ├── 客户/运费/安装费/备注
         ├── 汇总卡片 + 双按钮（生成报价单 PDF | 生成合同 PDF）
         ├── PDF 预览
         ├── 右侧：历史报价单 + 已生成合同
         └── 右侧：合同管理侧边栏
```

#### 5.3 页底双按钮（第 190-204 行）
```html
<div class="card mb-3 border-primary">
    <div class="card-body">
        <div class="d-flex justify-content-between align-items-center">
            <div>
                <span class="text-muted small">总计: </span>
                <strong class="text-danger fs-5" id="grandTotalDisplay">¥0</strong>
            </div>
            <div class="d-flex gap-2">
                <button class="btn btn-primary" onclick="generateFromTable()">
                    <i class="bi bi-filetype-pdf"></i> 生成报价单 PDF
                </button>
                <button class="btn btn-success" onclick="openContractModalFromQuotation()">
                    <i class="bi bi-file-earmark-pdf"></i> 生成合同 PDF
                </button>
            </div>
        </div>
    </div>
</div>
```

#### 5.4 新增核心函数：`openContractModalFromQuotation()`（第 776-862 行）

一键从报价单数据桥接到合同弹窗，自动预填所有字段：

```javascript
function openContractModalFromQuotation() {
    var data = getTableData();

    // 1. 客户名称 → cf_party
    document.getElementById('cf_party').value = data['客户名称'] || '';

    // 2. 产品摘要 → cf_content（如 "UPS-1000A x2, 电池-12V100AH x16"）
    var summaryParts = [];
    (data['产品列表'] || []).forEach(function(item) {
        if (item['型号'] && item['数量'] > 0) {
            summaryParts.push(item['型号'] + ' x' + item['数量']);
        }
    });
    if (data['电池配置']) {
        var batt = data['电池配置'];
        if (batt['型号'] && batt['所需电池数'] > 0) {
            summaryParts.push(batt['型号'] + ' x' + batt['所需电池数']);
        }
    }
    document.getElementById('cf_content').value = summaryParts.join(', ');

    // 3. 合计金额 → cf_amount
    document.getElementById('cf_amount').value = (data['合计'] || 0).toFixed(2);
    updateContractTotal();

    // 4. 运费/安装费/备注/交货地址
    document.getElementById('cf_freight').value = (data['运费'] || 0).toFixed(2);
    document.getElementById('cf_install').value = (data['安装费'] || 0).toFixed(2);
    document.getElementById('cf_remark').value = data['备注'] || '';

    // 5. 方向/角色默认值
    document.getElementById('cf_direction').value = '应收';
    document.getElementById('cf_my_role').value = '销售方';

    // 6. 复制产品列表行到合同产品表格
    resetContractProducts();
    (data['产品列表'] || []).forEach(function(item) {
        // 从 allProducts 查找规格
        var spec = '';
        for (var i = 0; i < allProducts.length; i++) {
            if (allProducts[i]['产品型号'] === item['型号']) {
                spec = allProducts[i]['规格'] || '';
                break;
            }
        }
        addContractProductRowWithData(item['型号'], spec, item['数量'] || 1, item['单价'] || 0);
    });

    // 7. 电池配置单独行（如果明细中未包含）
    if (data['电池配置'] && !productRows.some(p => p['类别'] === '蓄电池')) {
        addContractProductRowWithData(batt['型号'], batt['电池规格'] || '',
                                       batt['所需电池数'] || 0, batt['电池单价'] || 0);
    }

    // 8. 异步获取最新合同编号
    fetch('/api/contract-number').then(r => r.json()).then(d => {
        document.getElementById('cf_contract_no').value = d.contract_no || '';
    });
    document.getElementById('cf_contract_date').value = new Date().toISOString().split('T')[0];

    // 9. 打开合同模态框
    showModal('contractModal');
    showToast('信息已预填', '已从报价单自动填充合同信息，请核对后生成', 'info');
}
```

#### 5.5 新增辅助函数（第 864-881 行）
```javascript
function addContractProductRowWithData(model, spec, qty, price) {
    var tbody = document.getElementById('contractProductBody');
    var empty = document.getElementById('contractProductEmpty');
    if (empty) empty.remove();
    var rowCount = tbody.children.length;
    var subtotal = (qty || 0) * (price || 0);
    var tr = document.createElement('tr');
    tr.innerHTML = '<td>' + (rowCount + 1) + '</td>' +
        '<td><input class="form-control form-control-sm" name="cp_model" value="' + escapeHtml(model || '') + '" placeholder="UPS-500A"></td>' +
        '<td><input class="form-control form-control-sm" name="cp_spec" value="' + escapeHtml(spec || '') + '" placeholder="500VA/300W"></td>' +
        '<td><input type="number" class="form-control form-control-sm" name="cp_qty" value="' + (qty || 1) + '" min="1" oninput="onContractProductChange(this)"></td>' +
        '<td><input type="number" class="form-control form-control-sm text-end" name="cp_price" value="' + (price || 0).toFixed(2) + '" min="0" step="0.01" oninput="onContractProductChange(this)"></td>' +
        '<td><input class="form-control form-control-sm text-end bg-light" name="cp_subtotal" value="' + subtotal.toFixed(2) + '" readonly></td>' +
        '<td><button class="btn btn-sm text-danger p-0" onclick="this.closest(\'tr\').remove(); updateContractProductTotal();"><i class="bi bi-trash"></i></button></td>';
    tbody.appendChild(tr);
    updateContractProductTotal();
}
```

#### 5.6 合同管理侧边栏（新增，第 883-975 行）

页面右侧新增完整的合同管理模块：
- `loadSidebarContracts()` — 并行加载合同/客户/已生成合同数据
- `renderSidebarContracts()` — 渲染合同列表（支持搜索、分页 50 条）
- `renderGeneratedContracts()` — 渲染已生成合同文件列表
- 每个合同行有「预览PDF」和「编辑」按钮
- 每个已生成合同文件有「预览」「下载」「删除」按钮

#### 5.7 合同生成弹窗 JS（第 977-1160 行）

完整移植自 `contract.html`：
- `openContractModal()` — 打开合同弹窗，自动获取编号
- `onContractDirectionChange()` — 方向切换自动更新角色
- `updateContractAmountUpper()` — 金额自动转大写
- `amountToChineseUpper()` — 数字→中文大写转换
- `updateContractTotal()` — 更新总金额显示
- `resetContractProducts()` / `addContractProductRow()` — 产品明细表管理
- `onContractProductChange()` / `updateContractProductTotal()` — 实时计算
- `generateContract()` — 提交合同生成，含产品列表字段

#### 5.8 合同编辑功能（第 1168-1278 行）

- `editContract(contractNo)` — 在侧边栏点击编辑，打开编辑弹窗
- `saveContractEdit()` — 保存合同修改，含回款状态自动判定
- `deleteContractFromDB()` — 从数据库删除合同
- `deleteContractPDF(filename)` — 删除合同 PDF 文件

#### 5.9 通用工具函数（第 1280-1312 行）

- `escHtml()` / `escapeHtml()` — HTML 转义
- `showToast()` — Bootstrap Toast 通知
- `showModal()` / `hideModal()` — Bootstrap 5 Modal 安全操作（使用 getOrCreateInstance）
- `cleanupModalBackdrops()` — 清理残留遮罩层
- `showLoading()` / `hideLoading()` — 全屏加载遮罩

---

## 6. 优化 #6

### 问题
Dashboard 打开卡顿。`get_contracts()` 对每条合同调用 `get_client_by_name(party)`，后者每次都执行全量 `SELECT * FROM clients`。50 条合同 = 51 次数据库 I/O（N+1 查询）。

### 文件
`backend/database.py` 第 454-502 行

### 原代码
```python
def get_contracts(self) -> list:
    """获取所有合同（附带客户信息）"""
    conn = self._connect()
    try:
        rows = conn.execute("SELECT * FROM contracts ORDER BY contract_no").fetchall()
        contracts = []
        for r in rows:
            c = {
                "合同编号": r["contract_no"],
                # ... 其他字段 ...
                "交货地址": r["delivery_address"] if "delivery_address" in r.keys() else "",
            }
            # ❌ N+1 查询：每条合同都重新查询客户表
            party = c.get("对方名称", "")
            client_info = self.get_client_by_name(party)  # 内部调用 get_clients() → SELECT * FROM clients
            c["client"] = client_info
            contracts.append(c)
        return contracts
    finally:
        conn.close()
```

### 新代码
```python
def get_contracts(self) -> list:
    """获取所有合同（附带客户信息）

    通过一次性加载所有客户到内存 dict 消除 N+1 查询瓶颈。

    Returns:
        list[dict]: 合同列表，每个合同附带 client 字段
    """
    conn = self._connect()
    try:
        rows = conn.execute("SELECT * FROM contracts ORDER BY contract_no").fetchall()
        # ✅ 一次性加载所有客户到内存，消除 N+1 查询瓶颈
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
                "交货地址": r["delivery_address"] if "delivery_address" in r.keys() else "",
            }
            # 附带客户信息（从内存 dict 查找，O(1)）
            party = c.get("对方名称", "")
            c["client"] = client_map.get(party, {})
            contracts.append(c)
        return contracts
    finally:
        conn.close()
```

### 变更说明
- **性能提升**: 从 O(n) 次数据库查询降至 O(1) 次（仅 2 次 SELECT）
- **内存开销**: `client_map` 通常 <100 条记录，内存可忽略
- **行为等价**: `client_map` 返回的客户信息结构与原来 `get_client_by_name()` 完全一致
- **连接复用**: 使用当前事务连接，无需重复建立连接
- **向后兼容**: 所有调用方无需修改，返回的 `client` 字段结构不变

---

## 总结

| # | 文件 | 行数范围 | 变更类型 | 风险等级 |
|:--:|------|:--------:|:--------:|:--------:|
| 1 | `app.py` | 1127-1136 | 逻辑增强 | 低 |
| 2 | `contract.html` | 77 | 结构移动 | 低 |
| 2 | `data.html` | 112 | 结构移动 | 低 |
| 2 | `quote_contract.html` | 265 | 结构移动 | 低 |
| 3 | `data.html` | 237-286 | 逻辑修复 | 低 |
| 4 | `quotation.html` | 526 | 删除一行 | 极低 |
| 4 | `quote_contract.html` | 591 | 删除一行 | 极低 |
| 5 | `quote_contract.html` | 全文重构 | 重大重构 | 中 |
| 6 | `database.py` | 454-502 | 性能优化 | 低 |

**总计**: 6 项优化，涉及 6 个文件，新增约 500 行代码（主要是 #5 quote_contract.html 重构）

---

> 文档生成时间: 2026-06-01  
> 生成工具: Hermes Agent v0.15.1  
> Kanban Board: ups-web 项目  
