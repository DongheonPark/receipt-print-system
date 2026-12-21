#!/bin/bash
# 전표 기록(history.json)을 구글 드라이브에 백업한다.
# 매일 새벽 5시에 systemd 타이머가 부르고, 직접 실행해서 시험할 수도 있다:  bash ~/receipt-server/backup.sh
#
# 드라이브 폴더(기본 receipt-backup, 폴더변경.command 로 바꿀 수 있음)에 이렇게 쌓인다.
#   history_latest.json      가장 최근 백업 (매번 덮어씀)
#   history_YYYYMMDD.json    날짜별 사본 (최근 90일치만 보관, 그보다 오래된 것은 지움)
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
DATA_DIR="${DATA_DIR:-$HERE/data}"
# 백업 위치: 환경변수 BACKUP_REMOTE > data/backup_remote 파일(폴더변경.command 가 만듦) > 기본값
if [ -z "${BACKUP_REMOTE:-}" ] && [ -s "$DATA_DIR/backup_remote" ]; then
  BACKUP_REMOTE="$(head -n1 "$DATA_DIR/backup_remote" | tr -d '\r\n')"
fi
REMOTE="${BACKUP_REMOTE:-gdrive:receipt-backup}"
# 'gdrive:' 처럼 콜론으로 끝나면(폴더 ID 로 연결한 경우) 슬래시 없이 이어 붙인다
case "$REMOTE" in *:) JOIN="";; *) JOIN="/";; esac
KEEP_DAYS="${BACKUP_KEEP_DAYS:-90}"
SRC="$DATA_DIR/history.json"
STATUS="$DATA_DIR/backup_status.json"
export TZ=Asia/Seoul
mkdir -p "$DATA_DIR"

# 결과를 backup_status.json 에 적어 둔다. (서버 상태 화면이 읽는다)
report() {  # report true|false "메시지"
  python3 - "$STATUS" "$1" "$2" <<'PY'
import datetime, json, os, sys
path, ok, msg = sys.argv[1:4]
now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
try:
    prev = json.load(open(path))
except Exception:
    prev = {}
d = {"time": now, "ok": ok == "true", "message": msg,
     "last_ok": now if ok == "true" else prev.get("last_ok")}
json.dump(d, open(path + ".tmp", "w"), ensure_ascii=False)
os.replace(path + ".tmp", path)
PY
}
fail() { echo "백업 실패: $1"; report false "$1"; exit 1; }

[ -f "$SRC" ] || fail "기록 파일(history.json)이 없어요"
command -v rclone >/dev/null 2>&1 || fail "rclone 이 설치되지 않았어요"

TMP="$(mktemp)"; trap 'rm -f "$TMP"' EXIT
cp "$SRC" "$TMP"   # 인쇄 중에 바뀌어도 한 시점의 파일을 올린다
python3 -c 'import json,sys; assert isinstance(json.load(open(sys.argv[1])), list)' "$TMP" 2>/dev/null \
  || fail "기록 파일이 올바르지 않아 올리지 않았어요"

DAY="$(date +%Y%m%d)"
if ! OUT="$(rclone copyto "$TMP" "$REMOTE${JOIN}history_$DAY.json" 2>&1 && rclone copyto "$TMP" "$REMOTE${JOIN}history_latest.json" 2>&1)"; then
  fail "업로드 실패: $(echo "$OUT" | tail -1 | cut -c1-120)"
fi

# 90일이 지난 날짜별 사본 정리 (최신본은 남긴다). 실패해도 백업은 성공으로 본다.
rclone delete "$REMOTE" --min-age "${KEEP_DAYS}d" \
  --filter "- history_latest.json" --filter "+ history_????????.json" --filter "- *" >/dev/null 2>&1 || true

echo "백업 완료: history_$DAY.json ($(wc -c <"$TMP") 바이트)"
report true "history_$DAY.json 올림"
