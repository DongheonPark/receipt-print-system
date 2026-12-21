#!/usr/bin/env python3
"""수기 명세서 양식(PDF 1장)을 A4 가로 용지에 2개씩 배치한 인쇄용 PDF 로 만든다. (가운데 점선 포함)

  python3 make-2up.py                      → handwritten.pdf  →  handwritten_2up.pdf
  python3 make-2up.py 원본.pdf 결과.pdf

필요한 것: pypdf  (Pi 에서는  sudo apt install python3-pypdf)
양식 내용이 칸보다 크면 자동으로 줄여서 넣는다.
"""
import re, subprocess, sys
from pathlib import Path
from pypdf import PdfReader, PdfWriter, Transformation, PageObject
from pypdf.generic import DecodedStreamObject, NameObject

HERE = Path(__file__).resolve().parent
src = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "handwritten.pdf"
out = Path(sys.argv[2]) if len(sys.argv) > 2 else HERE / "handwritten_2up.pdf"

page = PdfReader(str(src)).pages[0]
PW, PH = float(page.mediabox.width), float(page.mediabox.height)

# 글자가 있는 영역(위에서부터의 좌표)을 pdftotext 로 구한다
xml = subprocess.run(["pdftotext", "-bbox", str(src), "-"], capture_output=True, text=True, check=True).stdout
boxes = [tuple(float(v) for v in m) for m in re.findall(
    r'xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)"', xml)]
if not boxes:
    sys.exit("양식에서 글자를 찾지 못했어요.")
PAD = 6
cx0 = max(0, min(b[0] for b in boxes) - PAD); cy0 = max(0, min(b[1] for b in boxes) - PAD)
cx1 = min(PW, max(b[2] for b in boxes) + PAD); cy1 = min(PH, max(b[3] for b in boxes) + PAD)
cw, ch = cx1 - cx0, cy1 - cy0

W, H = 841.89, 595.28            # A4 가로
cell = W / 2
# 한글에서 저장한 원본과 같은 여백으로 놓는다: 원본의 왼쪽 위 모서리를 각 칸의 왼쪽 위 모서리에 맞춘다.
# (칸 안에 들어가면 원래 크기 그대로, 안 들어가면 줄여서 넣는다)
s = min(cell / (cx1 + 8), H / (cy1 + 8), 1.0)
sheet = PageObject.create_blank_page(width=W, height=H)
for i in range(2):
    tx = i * cell
    ty = H - PH * s
    sheet.merge_transformed_page(page, Transformation().scale(s).translate(tx, ty))

# 가운데 점선
line = DecodedStreamObject()
line.set_data(("q 0.6 G 0.6 w [5 4] 0 d %.2f 18 m %.2f %.2f l S Q" % (cell, cell, H - 18)).encode())
sheet.merge_page(PageObject.create_blank_page(width=W, height=H)) if False else None
extra = PageObject.create_blank_page(width=W, height=H)
extra[NameObject("/Contents")] = line
sheet.merge_page(extra)

w = PdfWriter(); w.add_page(sheet); w.write(str(out))
print("만들었어요: %s  (배율 %d%%, 양식 %.0f×%.0f pt)" % (out.name, round(s * 100), cw, ch))
