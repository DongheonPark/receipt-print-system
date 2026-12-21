#!/bin/bash
# 구글 드라이브 백업 폴더를 '폴더 ID' 로 연결합니다. (폴더를 03.공장 안으로 옮기거나 이름을 바꾼 뒤에 실행)
# 먼저 '서버업데이트.command' 로 최신 서버 파일을 Pi 에 보낸 뒤에 실행하세요.
PI=pi@192.168.0.10
echo "Pi 에 접속해서 백업 폴더를 연결합니다. (비밀번호를 물을 수 있어요)"
echo
ssh -t "$PI" 'if [ -f ~/receipt-server/folder-setup.sh ]; then bash ~/receipt-server/folder-setup.sh; else echo "Pi 에 folder-setup.sh 가 없어요. 서버업데이트.command 를 먼저 실행해 주세요."; fi'
echo
read -p "엔터를 누르면 닫혀요"
