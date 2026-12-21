#!/bin/bash
# receipt-server 폴더를 Pi 로 보내고 서버를 다시 시작합니다.
cd "$(dirname "$0")"
PI=pi@192.168.0.10
if [ ! -f receipt-server/app.py ]; then
  echo "이 파일과 같은 폴더에 receipt-server 폴더가 있어야 해요."; read -p "엔터를 누르면 닫혀요"; exit 1
fi
echo "Pi 로 보내는 중..."
if ! rsync -a --exclude data --exclude __pycache__ receipt-server/ "$PI":~/receipt-server/; then
  scp -r receipt-server/* "$PI":~/receipt-server/ || { echo "복사에 실패했어요."; read -p "엔터를 누르면 닫혀요"; exit 1; }
fi
echo "서버 다시 시작 중..."
ssh "$PI" "sudo /usr/bin/systemctl restart receipt-printer && sleep 2 && systemctl is-active receipt-printer"
echo
echo "완료! (active 라고 나오면 정상)"
read -p "엔터를 누르면 닫혀요"
