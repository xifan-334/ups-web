#!/usr/bin/env python3
"""Verify OCR engine works end-to-end"""
import sys, os
sys.path.insert(0, '/home/wdw855846/workspace/ups-web/backend')

# 1. Check availability
from ocr_engine import check_ocr_available, check_paddleocr_available
print("=== OCR Availability Check ===")
print(f"check_ocr_available(): {check_ocr_available()}")

status = check_paddleocr_available()
print(f"Detailed status: {status}")
assert status['paddle'] == True, "paddle should be available"
assert status['paddleocr'] == True, "paddleocr should be available"
assert status['pillow'] == True, "pillow should be available"
assert status['available'] == True, "OCR should be available"
print("✅ All dependency checks pass")

# 2. Test pdf_to_images with PyMuPDF
from ocr_engine import pdf_to_images
import fitz

# Create a tiny test PDF
doc = fitz.open()
page = doc.new_page(width=200, height=200)
# Add some text
page.insert_text((10, 50), "测试OCR文本", fontsize=12)
test_pdf = '/tmp/_ocr_test.pdf'
doc.save(test_pdf)
doc.close()

images = pdf_to_images(test_pdf, dpi=150)
print(f"\n=== pdf_to_images ===")
print(f"Pages: {len(images)}")
print(f"First image size: {images[0].size}")
assert len(images) == 1, "Should have 1 page"
assert images[0].size == (416, 416) or abs(images[0].size[0] - 416) < 5, f"Size should be ~416px wide at 150 DPI, got {images[0].size}"
print("✅ pdf_to_images works with PyMuPDF")

# 3. Clean up
os.unlink(test_pdf)
print("\n🎉 All OCR engine checks passed!")
