#!/usr/bin/env python3
"""거래명세서 인쇄 서버.

라즈베리파이에서 돌린다. 웹 화면(static/index.html)에서 받은 수량·전잔금·입금·반품 값을
template.xlsx(Sheet1)에 채우고, LibreOffice 로 PDF 를 만든 뒤 CUPS(lp)로 인쇄한다.
수식(합계, 총합계, 총잔액)은 엑셀 템플릿의 것을 그대로 쓴다.

환경 변수(모두 선택):
  PRINTER_NAME   CUPS 프린터 이름 (기본 G2910)
  PRINT_OPTIONS  lp 에 붙일 옵션 (기본 "-o media=A4"). print_options.txt 가 있으면 그 파일이 우선
  PORT           웹 서버 포트 (기본 8080)
  TZ_NAME        날짜 기준 시간대 (기본 Asia/Seoul)
  DATA_DIR       잔액 기록 폴더 (기본 ./data)
  DRY_RUN=1      lp 를 호출하지 않고 인쇄한 것처럼만 처리 (시험용)
"""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

from flask import Flask, abort, jsonify, request, send_file, send_from_directory
from openpyxl import load_workbook

BASE = Path(__file__).resolve().parent
TEMPLATE = Path(os.environ.get("TEMPLATE", BASE / "template.xlsx"))
DATA_DIR = Path(os.environ.get("DATA_DIR", BASE / "data"))
WORK_DIR = Path(os.environ.get("WORK_DIR", Path(tempfile.gettempdir()) / "receipt-work"))
PRINTER = os.environ.get("PRINTER_NAME", "G2910")
def load_print_options():
    """인쇄 옵션. print_options.txt 가 있으면 그 내용(# 로 시작하는 줄은 주석)을 쓰고,
    없으면 환경변수 PRINT_OPTIONS, 그것도 없으면 "-o media=A4"."""
    f = BASE / "print_options.txt"
    if f.exists():
        lines = [ln.strip() for ln in f.read_text(encoding="utf-8").splitlines()
                 if ln.strip() and not ln.strip().startswith("#")]
        if lines:
            return " ".join(lines).split()
    return os.environ.get("PRINT_OPTIONS", "-o media=A4").split()


PRINT_OPTIONS = load_print_options()
FORMS_DIR = Path(os.environ.get("FORMS_DIR", BASE / "forms"))
HW_PDF = FORMS_DIR / "handwritten_2up.pdf"      # A4 가로, 양식 2개 (forms/make-2up.py 로 만든다)
HW_PER_SHEET = 2
HW_MAX_COPIES = 400


def load_hw_options():
    """수기 명세서 전용 인쇄 옵션. forms/print_options.txt 가 있으면 그 내용, 없으면 "-o media=A4".
    (거래명세서의 print_options.txt 와는 따로라서, 서로 영향을 주지 않는다.)"""
    f = FORMS_DIR / "print_options.txt"
    if f.exists():
        lines = [ln.strip() for ln in f.read_text(encoding="utf-8").splitlines()
                 if ln.strip() and not ln.strip().startswith("#")]
        if lines:
            return " ".join(lines).split()
    return ["-o", "media=A4"]


PORT = int(os.environ.get("PORT", "8080"))
DRY_RUN = os.environ.get("DRY_RUN") == "1"
SOFFICE = shutil.which("soffice") or shutil.which("libreoffice") or "soffice"

SHEET = "Sheet1"
FIRST_ROW, LAST_ROW = 10, 30      # 지점 행
COL_STORE, COL_QTY = 6, 12        # F열(품목=지점명), L열(수량)
HISTORY_FILE = DATA_DIR / "history.json"
# 도장: 기본은 흑백(stamp_bw.png). 원래 빨간 도장으로 인쇄하려면 STAMP_COLOR=1
STAMP = BASE / ("stamp.png" if os.environ.get("STAMP_COLOR") == "1" else "stamp_bw.png")
TOKEN_TTL = 60 * 60               # 미리보기 파일 보관 시간(초)

app = Flask(__name__, static_folder=None)
LO_LOCK = threading.Lock()
HISTORY_LOCK = threading.Lock()
TOKENS = {}                       # token -> dict(payload, pdf, png, printed)


# --------------------------------------------------------------------------- #
# 템플릿에서 지점 목록과 단가를 읽는다 (엑셀이 유일한 기준)
# --------------------------------------------------------------------------- #
def load_template_info():
    wb = load_workbook(TEMPLATE, read_only=False)
    ws = wb[SHEET]
    stores = [str(ws.cell(r, COL_STORE).value or "").strip() for r in range(FIRST_ROW, LAST_ROW + 1)]
    if not all(stores) or len(set(stores)) != len(stores):
        raise SystemExit("템플릿의 지점 목록(F10~F30)이 비어 있거나 중복돼 있습니다.")
    price = ws["P10"].value
    if not isinstance(price, (int, float)) or price <= 0:
        raise SystemExit("템플릿의 단가(P10)를 읽지 못했습니다.")
    return stores, int(price)


STORES, PRICE = load_template_info()


def now():
    if ZoneInfo is not None:
        try:
            return datetime.now(ZoneInfo(os.environ.get("TZ_NAME", "Asia/Seoul")))
        except Exception:
            pass
    return datetime.now()


def default_date():
    """엑셀의 =TODAY()+1 과 같은 규칙: 오늘 + 1일."""
    return (now().date() + timedelta(days=1)).isoformat()


# --------------------------------------------------------------------------- #
# 입력 검사
# --------------------------------------------------------------------------- #
def to_int(value, label, lo=None, hi=None, empty_ok=False):
    if value is None or (isinstance(value, str) and value.strip() == ""):
        if empty_ok:
            return 0
        raise ValueError(f"{label}을(를) 입력해 주세요.")
    try:
        number = int(str(value).replace(",", "").strip())
    except ValueError:
        raise ValueError(f"{label}이(가) 숫자가 아닙니다.") from None
    if lo is not None and number < lo:
        raise ValueError(f"{label}은(는) {lo:,} 이상이어야 합니다.")
    if hi is not None and number > hi:
        raise ValueError(f"{label}이(가) 너무 큽니다.")
    return number


def parse_payload(data):
    if not isinstance(data, dict):
        raise ValueError("요청 형식이 올바르지 않습니다.")
    raw = data.get("quantities") or {}
    unknown = [k for k in raw if k not in STORES]
    if unknown:
        raise ValueError(f"알 수 없는 지점: {', '.join(unknown)}")
    quantities = {s: to_int(raw.get(s), f"{s} 수량", 0, 99999, empty_ok=True) for s in STORES}
    total_qty = sum(quantities.values())
    return_qty = to_int(data.get("return_qty"), "반품 수량", 0, 99999, empty_ok=True)
    if return_qty > total_qty:
        raise ValueError("반품 수량이 총 수량보다 많습니다.")
    try:
        invoice_date = date.fromisoformat(str(data.get("date")))
    except ValueError:
        raise ValueError("날짜가 올바르지 않습니다.") from None
    unit_price = to_int(data.get("unit_price"), "단가", 1, 10**7) if data.get("unit_price") else PRICE
    return {
        "date": invoice_date.isoformat(),
        "unit_price": unit_price,   # 기록에 함께 저장 (나중에 단가가 바뀌어도 재인쇄가 그 당시 금액으로 나온다)
        "quantities": quantities,
        "return_qty": return_qty,
        "prev_balance": to_int(data.get("prev_balance"), "전잔금", -10**10, 10**10),
        "deposit": to_int(data.get("deposit"), "입금", -10**10, 10**10, empty_ok=True),
    }


def compute(p):
    """엑셀 수식과 같은 계산. 잔액 기록과 화면 확인용 (인쇄물의 값은 엑셀 수식이 계산한다)."""
    total_qty = sum(p["quantities"].values())
    net_qty = total_qty - p["return_qty"]
    amount = net_qty * p.get("unit_price", PRICE)                      # 합계금액 (Q33)
    grand = p["prev_balance"] + amount            # 총합계 (D35)
    balance = grand - p["deposit"]                # 총잔액 (N35)
    return {"total_qty": total_qty, "net_qty": net_qty, "amount": amount, "grand_total": grand, "balance": balance}


# --------------------------------------------------------------------------- #
# 엑셀 채우기 -> PDF -> PNG
# --------------------------------------------------------------------------- #
def add_stamp(ws):
    """원본의 도장은 '그림으로 채운 도형'이라 openpyxl 이 저장할 때 사라진다.
    같은 이미지를 원본과 같은 위치(오른쪽 위)에 그림으로 다시 넣는다."""
    if not STAMP.exists():
        return
    try:
        from openpyxl.drawing.image import Image as XLImage
        from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
        from openpyxl.drawing.xdr import XDRPositiveSize2D
        img = XLImage(str(STAMP))
        img.anchor = OneCellAnchor(
            _from=AnchorMarker(col=23, colOff=477683, row=0, rowOff=109569),
            ext=XDRPositiveSize2D(315057, 290634))
        ws.add_image(img)
    except ImportError:
        print("경고: Pillow 가 없어 도장을 넣지 못했습니다. sudo apt install python3-pil", flush=True)


def build_workbook(p, out_path):
    wb = load_workbook(TEMPLATE)
    for name in list(wb.sheetnames):
        if name != SHEET:          # 옛 양식(Sheet2)은 쓰지 않는다
            del wb[name]
    ws = wb[SHEET]
    for row, store in zip(range(FIRST_ROW, LAST_ROW + 1), STORES):
        ws.cell(row, COL_QTY).value = p["quantities"][store]
    if p.get("unit_price", PRICE) != PRICE:
        ws["P10"] = p["unit_price"]
    ws["L32"] = p["return_qty"] or None
    ws["E34"] = p["prev_balance"]
    ws["I35"] = p["deposit"] or None
    d = date.fromisoformat(p["date"])
    ws["C3"] = d
    ws["A10"] = d
    ws["C3"].number_format = "yyyy-mm-dd"   # 원본은 시스템 지역 설정을 따르는 형식이라 고정한다
    add_stamp(ws)
    wb.save(out_path)


def to_pdf(xlsx, outdir):
    profile = (WORK_DIR / "lo-profile").resolve()
    profile.mkdir(parents=True, exist_ok=True)
    cmd = [SOFFICE, f"-env:UserInstallation={profile.as_uri()}", "--headless", "--norestore",
           "--convert-to", "pdf", "--outdir", str(outdir), str(xlsx)]
    with LO_LOCK:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    pdf = Path(outdir) / (Path(xlsx).stem + ".pdf")
    if not pdf.exists():
        raise RuntimeError("PDF 변환에 실패했습니다: " + (result.stderr or result.stdout)[-300:])
    return pdf


def to_png(pdf):
    if not shutil.which("pdftoppm"):
        return None
    prefix = Path(pdf).with_suffix("")
    subprocess.run(["pdftoppm", "-png", "-r", "110", "-singlefile", str(pdf), str(prefix)],
                   check=True, capture_output=True, timeout=60)
    png = prefix.with_suffix(".png")
    return png if png.exists() else None


def pdf_pages(pdf):
    if not shutil.which("pdfinfo"):
        return None
    out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
    for line in out.splitlines():
        if line.startswith("Pages:"):
            return int(line.split()[1])
    return None


def cleanup_tokens():
    limit = time.time() - TOKEN_TTL
    for token in [t for t, v in TOKENS.items() if v["created"] < limit]:
        shutil.rmtree(WORK_DIR / token, ignore_errors=True)
        TOKENS.pop(token, None)


# --------------------------------------------------------------------------- #
# 잔액 기록 (날짜별 한 건. 같은 날짜를 다시 인쇄하면 덮어쓴다)
# --------------------------------------------------------------------------- #
def read_history():
    try:
        return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        app.logger.exception("history.json 을 읽지 못했습니다")
        return []


def write_history(entries):
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = HISTORY_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, HISTORY_FILE)


def record(p, c):
    entry = dict(p, balance=c["balance"], amount=c["amount"], printed_at=now().isoformat(timespec="seconds"))
    with HISTORY_LOCK:
        entries = [e for e in read_history() if e.get("date") != p["date"]]
        entries.append(entry)
        entries.sort(key=lambda e: e["date"])
        write_history(entries[-5000:])


def previous_balance(day):
    """day 보다 이전 날짜 중 가장 최근 기록의 총잔액."""
    with HISTORY_LOCK:
        older = [e for e in read_history() if e.get("date") < day]
    return (older[-1]["date"], older[-1]["balance"]) if older else (None, None)


def auto_prev(day):
    """전잔금 자동 입력값. 같은 날짜로 이미 인쇄한 기록이 있으면(다시 인쇄) 그때 쓴 전잔금,
    없으면 그 날짜 이전의 가장 최근 총잔액."""
    with HISTORY_LOCK:
        same = next((e for e in read_history() if e.get("date") == day), None)
    if same is not None:
        return {"balance": same["prev_balance"], "from_date": day, "same_day": True}
    from_date, balance = previous_balance(day)
    return {"balance": balance, "from_date": from_date, "same_day": False}


# --------------------------------------------------------------------------- #
# 웹 API
# --------------------------------------------------------------------------- #
def error(message, status=400):
    return jsonify(error=message), status


@app.get("/")
def index():
    return send_from_directory(BASE / "static", "index.html")


@app.get("/api/state")
def state():
    day = default_date()
    info = auto_prev(day)
    return jsonify(stores=STORES, unit_price=PRICE, printer=PRINTER, dry_run=DRY_RUN, print_options=" ".join(PRINT_OPTIONS),
                   default_date=day, prev_balance=info["balance"], prev_balance_date=info["from_date"])


# --------------------------------------------------------------------------- #
# 서버 상태 (홈 허브의 '서버 상태' 화면과 메인 화면 신호등이 읽는다)
# --------------------------------------------------------------------------- #
TEMP_BAD = 75.0        # 이 온도(°C) 이상이면 문제 (파이는 80°C 부터 성능을 낮춘다)
DISK_BAD_PCT = 85.0    # 저장 공간 사용률이 이 이상이거나
DISK_BAD_FREE = 1 << 30  # 남은 공간이 1GB 미만이면 '부족'
MEM_BAD_PCT = 90.0


def _run(cmd, timeout=3):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=dict(os.environ, LC_ALL="C"))
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception:
        return None, ""


def _cpu_temp():
    try:
        return int(Path("/sys/class/thermal/thermal_zone0/temp").read_text().strip()) / 1000.0
    except Exception:
        return None


def _meminfo():
    try:
        info = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, v = line.split(":", 1)
            info[k] = int(v.split()[0]) * 1024
        return info["MemTotal"], info.get("MemAvailable", info.get("MemFree", 0))
    except Exception:
        return None, None


def _uptime():
    try:
        return int(float(Path("/proc/uptime").read_text().split()[0]))
    except Exception:
        return None


def _throttle():
    """vcgencmd get_throttled -> (지금 저전압, 지금 성능 제한, 부팅 후 저전압 있었음). 못 읽으면 None."""
    if not shutil.which("vcgencmd"):
        return None
    rc, out = _run(["vcgencmd", "get_throttled"])
    try:
        v = int(out.strip().split("=")[1], 16)
    except Exception:
        return None
    return bool(v & 0x1), bool(v & 0x6), bool(v & 0x10000)


def _wifi():
    try:
        for line in Path("/proc/net/wireless").read_text().splitlines()[2:]:
            parts = line.split()
            return int(float(parts[3]))  # dBm
    except Exception:
        pass
    return None


def _usb_printer(root="/sys/bus/usb/devices"):
    """파이의 USB 에 Canon(제조사 04a9) 장치가 보이는지. 프린터를 끄면 USB 에서 사라진다.
    (CUPS 는 프린터가 꺼져 있어도 인쇄 명령이 올 때까지 '대기 중'으로 보이므로 따로 확인한다.)
    True/False, USB 정보를 읽을 수 없으면 None."""
    base = Path(root)
    if not base.is_dir():
        return None
    for dev in base.iterdir():
        try:
            if (dev / "idVendor").read_text().strip().lower() == "04a9":
                return True
        except Exception:
            continue
    return False


def _printer_state():
    """(상태 글자, 정상 여부|None). lpstat 이 없으면 확인 불가."""
    if DRY_RUN:
        return "시험 모드", True
    if not shutil.which("lpstat"):
        return "확인 불가", None
    rc, out = _run(["lpstat", "-p", PRINTER])
    low = out.lower()
    if rc not in (0, None) or "invalid" in low or "does not exist" in low:
        return "프린터 등록 없음", False
    if _usb_printer() is False:
        return "USB 연결 안 됨", False
    if "disabled" in low:
        return "멈춤 (확인 필요)", False
    if "now printing" in low:
        return "인쇄 중", True
    if "idle" in low:
        return "대기 중", True
    return "알 수 없음", None


def _fmt_bytes(n):
    if n >= (1 << 30):
        return f"{n / (1 << 30):.1f}GB"
    if n >= (1 << 20):
        return f"{n / (1 << 20):.1f}MB"
    return f"{n / 1024:.0f}KB"


def _fmt_uptime(sec):
    d, rem = divmod(sec, 86400)
    h, rem = divmod(rem, 3600)
    return (f"{d}일 " if d else "") + (f"{h}시간 " if (d or h) else "") + f"{rem // 60}분"


def status_info():
    items, problems = [], []

    def add(key, label, value, ok=True, bar=None, sub=None):
        items.append({"key": key, "label": label, "value": value, "ok": ok, "bar": bar, "sub": sub})
        if ok is False:
            problems.append(label)

    temp = _cpu_temp()
    if temp is None:
        add("temp", "CPU 온도", "확인 불가", None)
    else:
        add("temp", "CPU 온도", f"{temp:.1f}°C", temp < TEMP_BAD, bar=min(100, temp),
            sub=f"{TEMP_BAD:.0f}°C 넘으면 경고" if temp < TEMP_BAD else "너무 뜨거워요. 통풍을 확인해 주세요")

    try:
        du = shutil.disk_usage(DATA_DIR if DATA_DIR.exists() else BASE)
        pct = du.used / du.total * 100
        low = pct >= DISK_BAD_PCT or du.free < DISK_BAD_FREE
        add("disk", "저장 공간", f"{_fmt_bytes(du.free)} 남음", not low, bar=pct,
            sub=f"전체 {_fmt_bytes(du.total)} 중 {pct:.0f}% 사용" + (" · 공간이 부족해요" if low else ""))
        disk_low, disk_free = low, du.free
    except Exception:
        add("disk", "저장 공간", "확인 불가", None)
        disk_low, disk_free = False, None

    total, avail = _meminfo()
    if total:
        mp = (total - avail) / total * 100
        add("mem", "메모리", f"{mp:.0f}% 사용", mp < MEM_BAD_PCT, bar=mp, sub=f"전체 {_fmt_bytes(total)}")

    th = _throttle()
    if th is not None:
        under, limited, was = th
        if under:
            add("power", "전원", "전압이 낮아요", False, sub="전원 어댑터나 케이블을 확인해 주세요")
        elif limited:
            add("power", "전원", "성능 제한 중", False, sub="온도나 전원 때문에 느려졌어요")
        else:
            add("power", "전원", "정상", True, sub="부팅 후 저전압이 있었어요" if was else None)

    pstate, pok = _printer_state()
    add("printer", f"프린터 {PRINTER}", pstate, pok,
        sub="USB 케이블과 전원 코드를 확인해 주세요" if pstate == "USB 연결 안 됨" else None)

    if not DRY_RUN and shutil.which("lpstat"):
        rc, out = _run(["lpstat", "-r"])
        running = "is running" in out.lower()
        add("cups", "인쇄 관리(CUPS)", "실행 중" if running else "꺼져 있어요", running)

    w = _wifi()
    if w is not None:
        add("wifi", "와이파이 신호", f"{w} dBm", w > -80, sub="-70 이상이면 좋음, -80 이하는 약함")

    # 구글 드라이브 백업 (backup.sh 가 남긴 backup_status.json 을 읽는다)
    try:
        bs = json.loads((DATA_DIR / "backup_status.json").read_text(encoding="utf-8"))
    except Exception:
        bs = None
    if not bs:
        add("backup", "드라이브 백업", "설정 전", None, sub="백업설정.command 로 설정할 수 있어요")
    else:
        try:
            last = datetime.fromisoformat(bs.get("last_ok")).astimezone(now().tzinfo) if bs.get("last_ok") else None
        except Exception:
            last = None
        if last:
            days = (now().date() - last.date()).days
            when = ("오늘" if days == 0 else "어제" if days == 1 else f"{days}일 전") + f" {last:%H:%M}"
            stale = (now() - last).total_seconds() > 30 * 3600
        else:
            when, stale = "없음", True
        if not bs.get("ok"):
            add("backup", "드라이브 백업", "실패", False, sub=str(bs.get("message", ""))[:80] + (f" · 마지막 성공 {when}" if last else ""))
        elif stale:
            add("backup", "드라이브 백업", when, False, sub="새벽 5시 백업이 돌지 않았어요")
        else:
            add("backup", "드라이브 백업", f"{when} 완료", True, sub=bs.get("message"))

    up = _uptime()
    if up is not None:
        add("uptime", "켜진 지", _fmt_uptime(up), None)
    try:
        hf = HISTORY_FILE.stat().st_size
        add("history", "전표 기록 파일", _fmt_bytes(hf), None)
    except Exception:
        pass

    return {"ok": not problems, "problems": problems, "disk_low": disk_low, "disk_free": disk_free, "items": items,
            "checked_at": now().isoformat(timespec="seconds")}


@app.get("/api/status")
def api_status():
    return jsonify(status_info())


@app.get("/api/prev-balance")
def prev_balance_api():
    day = request.args.get("date", "")
    try:
        date.fromisoformat(day)
    except ValueError:
        return error("날짜가 올바르지 않습니다.")
    return jsonify(auto_prev(day))


@app.get("/api/weekly")
def weekly_api():
    """지점별 최근 N일(기본 7일) 주문량. 기간의 끝은 오늘 전표의 발행일(기본 내일)이다."""
    try:
        n = max(1, min(31, int(request.args.get("days", "7"))))
    except ValueError:
        n = 7
    end = date.fromisoformat(request.args.get("end") or default_date())
    days = [(end - timedelta(days=i)).isoformat() for i in range(n - 1, -1, -1)]
    with HISTORY_LOCK:
        by_day = {e["date"]: e for e in read_history() if e.get("date") in days}
    rows = []
    for store in STORES:
        qty = [by_day[d]["quantities"].get(store, 0) if d in by_day else None for d in days]
        vals = [q for q in qty if q is not None]
        rows.append({"name": store, "qty": qty, "total": sum(vals),
                     "avg": round(sum(vals) / len(vals), 1) if vals else 0})
    day_totals = [sum(by_day[d]["quantities"].get(st, 0) for st in STORES) if d in by_day else None for d in days]
    return jsonify(dates=days, printed=[d in by_day for d in days], stores=rows, day_totals=day_totals)


@app.get("/api/monthly")
def monthly_api():
    """월별 매출. 기록의 발행일 기준으로 달마다 합계금액·수량·입금을 모으고, 그 달의 일별 내역도 함께 준다.
    기간은 오늘 전표의 발행일이 속한 달까지 최근 N개월(기본 12)."""
    try:
        n = max(1, min(60, int(request.args.get("months", "12"))))
    except ValueError:
        n = 12
    end = date.fromisoformat(default_date())
    y, m = end.year, end.month
    keys = []
    for _ in range(n):
        keys.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    keys.reverse()
    groups = {k: [] for k in keys}
    with HISTORY_LOCK:
        for e in read_history():
            k = (e.get("date") or "")[:7]
            if k in groups:
                groups[k].append(e)
    months = []
    for k in keys:
        days = []
        for e in sorted(groups[k], key=lambda x: x["date"]):
            qty = sum((e.get("quantities") or {}).values()) - (e.get("return_qty") or 0)
            days.append({"date": e["date"], "qty": qty, "amount": e.get("amount", 0),
                         "deposit": e.get("deposit") or 0, "balance": e.get("balance", 0)})
        months.append({"month": k, "amount": sum(d["amount"] for d in days), "qty": sum(d["qty"] for d in days),
                       "deposit": sum(d["deposit"] for d in days), "days": len(days), "entries": days})
    return jsonify(months=months)


@app.get("/api/history")
def history_api():
    # ?date=YYYY-MM-DD 는 그 날짜 기록 하나, ?limit=N(1~100)은 최근 N개. 아무것도 없으면 예전처럼 15개.
    entries = read_history()
    day = (request.args.get("date") or "").strip()
    if day:
        return jsonify(entries=[e for e in entries if e.get("date") == day][:1])
    try:
        limit = int(request.args.get("limit", "15"))
    except ValueError:
        limit = 15
    limit = max(1, min(limit, 100))
    return jsonify(entries=list(reversed(entries))[:limit])


@app.post("/api/render")
def render():
    try:
        payload = parse_payload(request.get_json(silent=True))
    except ValueError as exc:
        return error(str(exc))
    cleanup_tokens()
    token = uuid.uuid4().hex
    workdir = WORK_DIR / token
    workdir.mkdir(parents=True, exist_ok=True)
    try:
        xlsx = workdir / "receipt.xlsx"
        build_workbook(payload, xlsx)
        pdf = to_pdf(xlsx, workdir)
        png = to_png(pdf)
    except Exception as exc:  # 변환 실패는 화면에 알린다
        app.logger.exception("render failed")
        shutil.rmtree(workdir, ignore_errors=True)
        return error(f"문서를 만들지 못했습니다. {exc}", 500)
    pages = pdf_pages(pdf)
    TOKENS[token] = {"payload": payload, "pdf": pdf, "png": png, "printed": False, "created": time.time()}
    return jsonify(token=token, png_url=f"/api/render/{token}.png" if png else None,
                   pages=pages, summary=compute(payload))


@app.get("/api/render/<token>.png")
def render_png(token):
    item = TOKENS.get(token)
    if not item or not item["png"]:
        abort(404)
    return send_file(item["png"], mimetype="image/png", max_age=0)


@app.post("/api/print")
def print_api():
    data = request.get_json(silent=True) or {}
    item = TOKENS.get(str(data.get("token")))
    if not item:
        return error("미리보기가 만료됐어요. 미리보기를 다시 만들어 주세요.", 410)
    if item["printed"]:
        return error("이미 인쇄한 문서예요. 다시 인쇄하려면 미리보기를 다시 만들어 주세요.", 409)
    payload = item["payload"]
    summary = compute(payload)
    if DRY_RUN:
        job = "DRY-RUN"
    else:
        cmd = ["lp", "-d", PRINTER, "-n", "1", *PRINT_OPTIONS, "-t", "receipt-" + payload["date"], str(item["pdf"])]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        except FileNotFoundError:
            return error("lp 명령을 찾지 못했습니다. CUPS가 설치돼 있는지 확인해 주세요.", 500)
        if result.returncode != 0:
            return error("인쇄 요청에 실패했습니다. " + (result.stderr or "").strip()[:200], 500)
        job = result.stdout.strip()
    item["printed"] = True
    record(payload, summary)
    return jsonify(job=job, summary=summary)


# --------------------------------------------------------------------------- #
# 수기 명세서 (빈 양식을 그대로 여러 장 인쇄)
# --------------------------------------------------------------------------- #
@app.get("/handwritten")
def handwritten_page():
    return send_from_directory(BASE / "static", "handwritten.html")


@app.get("/api/handwritten/info")
def handwritten_info():
    return jsonify(available=HW_PDF.exists(), per_sheet=HW_PER_SHEET, max_copies=HW_MAX_COPIES,
                   printer=PRINTER, dry_run=DRY_RUN)


@app.get("/api/handwritten/preview.png")
def handwritten_preview():
    if not HW_PDF.exists():
        abort(404)
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    png = WORK_DIR / f"hw_{int(HW_PDF.stat().st_mtime)}.png"
    if not png.exists():
        if not shutil.which("pdftoppm"):
            abort(404)
        prefix = png.with_suffix("")
        subprocess.run(["pdftoppm", "-png", "-r", "90", "-singlefile", str(HW_PDF), str(prefix)],
                       check=True, capture_output=True, timeout=60)
    return send_file(png, mimetype="image/png", max_age=0)


@app.post("/api/handwritten/print")
def handwritten_print():
    if not HW_PDF.exists():
        return error("수기 명세서 양식 파일이 없어요. forms 폴더를 확인해 주세요.", 404)
    data = request.get_json(silent=True) or {}
    try:
        copies = int(data.get("copies"))
    except (TypeError, ValueError):
        return error("장수를 숫자로 입력해 주세요.")
    if copies < 1 or copies > HW_MAX_COPIES:
        return error(f"장수는 1~{HW_MAX_COPIES} 사이로 입력해 주세요.")
    sheets = -(-copies // HW_PER_SHEET)
    if DRY_RUN:
        job = "DRY-RUN"
    else:
        cmd = ["lp", "-d", PRINTER, "-n", str(sheets), *load_hw_options(), "-t", "handwritten", str(HW_PDF)]
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        except FileNotFoundError:
            return error("lp 명령을 찾지 못했습니다. CUPS가 설치돼 있는지 확인해 주세요.", 500)
        if result.returncode != 0:
            return error("인쇄 요청에 실패했습니다. " + (result.stderr or "").strip()[:200], 500)
        job = result.stdout.strip()
    return jsonify(job=job, copies=copies, sheets=sheets)


if __name__ == "__main__":
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    app.run(host="0.0.0.0", port=PORT, threaded=True)
