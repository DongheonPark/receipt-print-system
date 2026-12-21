#!/bin/bash
# 드라이브 백업 폴더를 '폴더 ID' 로 연결한다. (Mac 의 '폴더변경.command' 가 대신 실행해 준다)
# 폴더 이름이나 위치(예: 03.공장 안)는 드라이브에서 마음대로 바꿔도 되고, ID 는 그대로다.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
DATA_DIR="${DATA_DIR:-$HERE/data}"

command -v rclone >/dev/null 2>&1 || { echo "rclone 이 없어요. 백업설정.command 를 먼저 실행해 주세요."; exit 1; }
rclone listremotes | grep -q '^gdrive:$' || { echo "'gdrive' 연결이 없어요. 백업설정.command 를 먼저 실행해 주세요."; exit 1; }

cat <<'GUIDE'
구글 드라이브에서 백업 폴더(rclone 이 만든 폴더)를 열고,
주소창의 주소를 통째로 붙여넣거나, 주소 끝의 ID 만 붙여넣어 주세요.
  예) https://drive.google.com/drive/folders/1AbCdEf...
GUIDE
read -r -p "폴더 주소 또는 ID: " IN
ID="$(printf '%s' "$IN" | sed -E 's#.*/folders/([A-Za-z0-9_-]+).*#\1#; s#.*[?&]id=([A-Za-z0-9_-]+).*#\1#')"
ID="$(printf '%s' "$ID" | tr -d '[:space:]')"
if ! printf '%s' "$ID" | grep -Eq '^[A-Za-z0-9_-]{15,}$'; then
  echo "폴더 ID 를 알아보지 못했어요. 주소 전체를 다시 붙여넣어 주세요."
  exit 1
fi

# rclone 설정 파일은 건드리지 않고, 폴더 ID 를 '연결 문자열'로 붙여 쓴다. (gdrive,root_folder_id=ID:)
REMOTE="gdrive,root_folder_id=$ID:"
echo "폴더 ID: ${ID:0:6}…(${#ID}자) 로 연결을 시도합니다. (최대 60초)"

if ! LSOUT="$(timeout 60 rclone lsf "$REMOTE" 2>&1)"; then
  echo
  echo "이 폴더에 접근하지 못했어요. (설정은 바꾸지 않았어요)"
  echo "$LSOUT" | tail -3 | cut -c1-160
  echo " - rclone 이 만든 폴더(원래 receipt-backup 이던 폴더)의 주소가 맞는지 확인해 주세요."
  echo " - 직접 만든 폴더(예: 03.공장 자체)는 현재 권한(drive.file)으로 열 수 없어요."
  exit 1
fi

mkdir -p "$DATA_DIR"
printf '%s\n' "$REMOTE" > "$DATA_DIR/backup_remote"
echo "연결 완료. 시험 백업을 합니다."
echo
if bash "$HERE/backup.sh"; then
  echo
  echo "성공! 이제 이 폴더에 매일 새벽 5시에 백업돼요."
  echo "폴더 안에 history_latest.json 과 날짜별 파일이 있는지 확인해 보세요."
else
  echo "시험 백업에 실패했어요. 위 메시지를 확인해 주세요."
  exit 1
fi
