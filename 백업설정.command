#!/bin/bash
# 구글 드라이브 자동 백업(매일 새벽 5시)을 처음 한 번 설정합니다.
# 먼저 '서버업데이트.command' 를 실행해서 최신 서버 파일을 Pi 에 보낸 뒤에 실행하세요.
PI=pi@192.168.0.10
echo "Pi 에 접속해서 백업을 설정합니다."
echo "(구글 로그인용 연결을 위해 포트 53682 를 열어 둡니다. 중간에 Pi 비밀번호를 물을 수 있어요.)"
echo
ssh -t -L 53682:localhost:53682 "$PI" 'if [ -f ~/receipt-server/backup-setup.sh ]; then bash ~/receipt-server/backup-setup.sh; else echo "Pi 에 backup-setup.sh 가 없어요. 서버업데이트.command 를 먼저 실행해 주세요."; fi'
echo
read -p "엔터를 누르면 닫혀요"
