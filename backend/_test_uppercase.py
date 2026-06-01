import sys
sys.path.insert(0, '/home/wdw855846/workspace/ups-web')
from backend.money_utils import amount_to_uppercase

tests = [
    (48000.00, '肆万捌仟元整'),
    (1234.56, '壹仟贰佰叁拾肆元伍角陆分'),
    (100.10, '壹佰元壹角整'),
    (0, '零元整'),
    (None, '零元整'),
    (999999999.99, None),
    (0.01, None),
    (100000, None),
    (1080.20, None),
]
for val, expected in tests:
    result = amount_to_uppercase(val)
    status = 'OK' if (expected is None or result == expected) else 'FAIL'
    extra = f' (expected {expected!r})' if expected else ''
    print(f'{status}: amount_to_uppercase({val!r}) = {result!r}{extra}')
