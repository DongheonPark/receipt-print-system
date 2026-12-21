#!/bin/bash
# 구글 드라이브 자동 백업(매일 새벽 5시)을 설정한다. Pi 에서 한 번만 실행하면 된다.
#   (Mac 의 '백업설정.command' 가 이 파일을 대신 실행해 준다)
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
ME="$(id -un)"
chmod +x "$HERE/backup.sh"

echo "== 1/4 rclone 설치 확인 =="
if ! command -v rclone >/dev/null 2>&1; then
  sudo apt-get update -qq
  sudo apt-get install -y rclone
fi
rclone version | head -1

echo
echo "== 2/4 매일 새벽 5시 자동 실행 등록 =="
sed -e "s|^User=.*|User=$ME|" -e "s|/home/pi/receipt-server|$HERE|" "$HERE/receipt-backup.service" | sudo tee /etc/systemd/system/receipt-backup.service >/dev/null
sudo cp "$HERE/receipt-backup.timer" /etc/systemd/system/receipt-backup.timer
sudo systemctl daemon-reload
sudo systemctl enable --now receipt-backup.timer
systemctl list-timers receipt-backup.timer --no-pager | head -3

echo
echo "== 3/4 구글 드라이브 연결 =="
DO_CONNECT=1
if rclone listremotes | grep -q '^gdrive:$'; then
  echo "이미 'gdrive' 연결이 있어요."
  read -p "지우고 새로 연결할까요? (y/N) " ANS
  if [ "$ANS" = "y" ] || [ "$ANS" = "Y" ]; then
    rclone config delete gdrive
  else
    DO_CONNECT=0
  fi
fi

if [ "$DO_CONNECT" = "1" ]; then
  cat <<'GUIDE'
구글 클라우드에서 만든 '내 OAuth 클라이언트'의 값을 붙여넣어 주세요.
  - 보안 비밀번호는 입력해도 화면에 보이지 않아요. (붙여넣고 엔터)
  - 권한은 'drive.file' (rclone 이 만든 파일만) 로 자동 설정돼요.
GUIDE
  read -r -p "클라이언트 ID: " CID
  read -r -s -p "클라이언트 보안 비밀번호: " CSEC; echo
  if [ -z "$CID" ] || [ -z "$CSEC" ]; then
    echo "값이 비어 있어요. 이 파일을 다시 실행해 주세요."
    exit 1
  fi
  echo
  echo "곧 'http://127.0.0.1:53682/auth?state=...' 주소가 나옵니다."
  echo "그 주소를 Mac 의 브라우저에 붙여넣고 구글 로그인 → 허용 을 누르세요."
  echo "('확인되지 않은 앱' 경고가 나오면 내가 만든 앱이므로 '고급' → '계속' 으로 진행)"
  echo
  rclone config create gdrive drive client_id="$CID" client_secret="$CSEC" scope=drive.file
  unset CID CSEC
fi

echo
echo "== 4/4 시험 백업 =="
if bash "$HERE/backup.sh"; then
  echo
  echo "성공! 구글 드라이브의 'receipt-backup' 폴더를 확인해 보세요."
  echo "이제 매일 새벽 5시에 자동으로 백업됩니다."
else
  echo
  echo "시험 백업에 실패했어요. 위 메시지를 확인해 주세요. (연결을 다시 하려면 이 파일을 다시 실행)"
  exit 1
fi
