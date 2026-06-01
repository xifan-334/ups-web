"""Fix parser.py: review fixes for t_4adbca56"""
import os

path = '/home/wdw855846/workspace/ups-web/backend/parsers.py'
with open(path, 'r', encoding='utf-8') as f:
    content = f.read()

# Make all 7 fixes:

# 1. P0: line 546 - code_num -> code_num[:12]
content = content.replace(
    'result["发票代码"] = code_num  # 完整20位',
    'result["发票代码"] = code_num[:12]  # 前12位',
    1
)

# 2. Line 550: 发票代码 [：:\\s] — fix \\\\s -> \\s in raw string
content = content.replace(
    r"r'发票代码[：:\\s]*(\d{12})'",
    r"r'发票代码[：:\s]*(\d{12})'",
    1
)

# 3. Line 553: 发票号码 [：:\\s] — fix \\\\s -> \\s in raw string
content = content.replace(
    r"r'发票号码[：:\\s]*(\d{8,12})'",
    r"r'发票号码[：:\s]*(\d{8,12})'",
    1
)

# 4. Line 583: 购买方 [：:\\s] — fix \\\\s -> \\s
content = content.replace(
    r"r'购买方[信]?[息]?[：:\\s]*\\n.*?\\n名\\s*称[：:]\\s*([^\\n]{2,40})'",
    r"r'购买方[信]?[息]?[：:\s]*\n.*?\n名\s*称[：:]\s*([^\n]{2,40})'",
    1
)

# 5. Line 592: 销售方 - all double backslashes
content = content.replace(
    r"r'销售方[信]?[息]?[：:\\s]*\\n.*?\\n名\\s*称[：:]\\s*([^\\n]{2,40})'",
    r"r'销售方[信]?[息]?[：:\s]*\n.*?\n名\s*称[：:]\s*([^\n]{2,40})'",
    1
)

# 6. Line 603: 开票人 first fallback
content = content.replace(
    r"r'开票人[：:\\s]*(?:\S+\s*\n\s*)?(\d{20})\s*(?:\n\s*|\s+)(20\d{2})[^\n]*\n\s*([^\n]{2,40})'",
    r"r'开票人[：:\s]*(?:\S+\s*\n\s*)?(\d{20})\s*(?:\n\s*|\s+)(20\d{2})[^\n]*\n\s*([^\n]{2,40})'",
    1
)

# 7. Line 610: 开票人 second fallback
content = content.replace(
    r"r'开票人[：:\\s]*(?:\S+\s*\n\s*)?\d{20}\s*(?:\n\s*|\s+)20\d{2}[^\n]*\n\s*[^\n]{2,40}\s*\n\s*\S+\s*\n\s*([^\n]{2,40})'",
    r"r'开票人[：:\s]*(?:\S+\s*\n\s*)?\d{20}\s*(?:\n\s*|\s+)20\d{2}[^\n]*\n\s*[^\n]{2,40}\s*\n\s*\S+\s*\n\s*([^\n]{2,40})'",
    1
)

with open(path, 'w', encoding='utf-8') as f:
    f.write(content)

print("Fixes applied.")
print(f"File size: {os.path.getsize(path)} bytes")

# Verify: check for remaining double-backslash issues
import re
# Check for double-backslash before s/n in raw string patterns
with open(path, 'r', encoding='utf-8') as f:
    lines = f.readlines()

issues = []
for i, line in enumerate(lines):
    # Look for raw strings with \\s or \\n (two backslashes) - which are wrong in regex context
    if 'r\'' in line and ('\\\\s' in line or '\\\\n' in line):
        issues.append(f"  L{i+1}: {line.rstrip()}")

if issues:
    print(f"\n⚠ Remaining issues ({len(issues)}):")
    for iss in issues:
        print(iss)
else:
    print("\n✓ No remaining double-backslash issues!")
