#!/usr/bin/env python3
"""Test vertical parser on all 8 PDFs"""
import fitz, os, re, sys
sys.path.insert(0, '/home/wdw855846/workspace/ups-web')

# ====== Helper functions ======
UNITS = {'台', '套', '只', '个', '项', '次', '节', '组'}

def is_numeric(text):
    try:
        float(text)
        return True
    except (ValueError, TypeError):
        return False

def is_spec_line(text):
    """判断是否为规格型号（而非品名续行）"""
    if '*' in text:
        return False  # 含*的是品名类别码
    # 纯字母数字+常见符号 → 规格型号
    if re.match(r'^[A-Za-z0-9/\-\.\s\(\)]+$', text):
        return True
    # 中英文混合但含较多字母数字 → 如"科华RS485Y3"
    alpha_digits = sum(1 for c in text if c.isalnum() and ord(c) < 128)
    if alpha_digits >= 4 and len(text) >= 4:
        return True
    return False

def parse_vertical_items(lines):
    items = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.startswith('*'):
            i += 1
            continue
        
        # 1. 品名
        name = line
        i += 1
        spec = ''
        
        # 收集品名后、税率前的中同行
        while i < len(lines):
            cur = lines[i]
            if re.match(r'^\d+%$', cur):
                break
            if cur in UNITS:
                break
            if is_numeric(cur):
                break
            if cur.startswith('*'):
                break
            
            # 非特殊行 → 规格型号(首次)或品名续行
            if not spec and is_spec_line(cur):
                spec = cur
            else:
                name += cur
            i += 1
        
        # 2. 税率
        tax_rate = ''
        if i < len(lines) and re.match(r'^\d+%$', lines[i]):
            tax_rate = lines[i]
            i += 1
        
        # 3. 单位（可选）
        unit = ''
        if i < len(lines) and lines[i] in UNITS:
            unit = lines[i]
            i += 1
        
        # 4. 数字区域：金额 税额 单价 数量
        nums = []
        while i < len(lines):
            try:
                v = float(lines[i])
                nums.append(v)
                i += 1
            except (ValueError, TypeError):
                break
        
        if nums:
            amount = nums[0]            # 金额
            tax_amount = nums[1] if len(nums) >= 2 else 0.0
            unit_price = nums[-2] if len(nums) >= 3 else amount
            qty = int(nums[-1]) if nums else 1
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


# ====== Test ======
pdf_dir = '/home/wdw855846/.hermes/webui/attachments/952c1189a102/'
files = sorted([f for f in os.listdir(pdf_dir) if f.endswith('.pdf')])

total_items = 0
total_errors = 0

for f in files:
    path = os.path.join(pdf_dir, f)
    doc = fitz.open(path)
    text = ''
    for page in doc:
        text += page.get_text()
    doc.close()
    
    # Find 开票人 and extract data after it
    idx = text.find('开票人')
    if idx < 0:
        print(f'{f}: no 开票人 found, skipping')
        continue
    
    after = text[idx + 3:]
    raw_lines = [l.strip() for l in after.split('\n') if l.strip()]
    
    # Skip to first * line
    data_start = 0
    for j, l in enumerate(raw_lines):
        if l.startswith('*'):
            data_start = j
            break
    else:
        print(f'{f}: no * items found')
        continue
    
    data_lines = raw_lines[data_start:]
    
    items = parse_vertical_items(data_lines)
    total_items += len(items)
    
    # Verify each item
    file_errors = 0
    for item in items:
        name = item['品名'][:40]
        qty = item['数量']
        price = item['单价']
        amount = item['金额']
        tax = item['税额']
        
        # Check if amount ≈ price * qty (with rounding tolerance)
        expected = round(price * qty, 2)
        if amount > 0 and abs(amount - expected) > 0.06:
            print(f'  ERROR: amount={amount} != price({price})*qty({qty})={expected}')
            print(f'    Item: {name}')
            file_errors += 1
    
    if file_errors:
        print(f'{f}: {len(items)} items, {file_errors} errors')
    else:
        print(f'{f}: {len(items)} items, ALL OK')
    total_errors += file_errors
    
    # Print each item
    for item in items:
        spec = item['规格型号'] or '-'
        unit = item['单位'] or '-'
        print(f'    [{item["品名"][:40]:40s}] 规格={spec:12s}  税率={item["税率"]:4s}  单位={unit:3s}  '
              f'数量={item["数量"]:2d}  单价={item["单价"]:8.2f}  金额={item["金额"]:8.2f}  税额={item["税额"]:6.2f}')

print(f'\nTotal: {total_items} items across {len(files)} files, {total_errors} errors')
