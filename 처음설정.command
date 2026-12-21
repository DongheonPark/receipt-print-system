#!/bin/bash
# 처음 한 번만 실행합니다. 이후 업데이트에서 비밀번호를 묻지 않게 설정합니다.
PI=pi@192.168.0.10
echo "== 1/3 Mac 인증 키 준비 =="
[ -f ~/.ssh/id_ed25519 ] || ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519
echo
echo "== 2/3 Pi 에 키 등록 (Pi 비밀번호를 한 번 물어봅니다) =="
ssh-copy-id "$PI" || { echo "실패했어요. Pi 주소와 비밀번호를 확인해 주세요."; read -p "엔터를 누르면 닫혀요"; exit 1; }
echo
echo "== 3/3 서버 재시작 명령만 비밀번호 없이 허용 (Pi 비밀번호를 한 번 더 물어봅니다) =="
ssh -t "$PI" 'echo "pi ALL=(ALL) NOPASSWD: /usr/bin/systemctl restart receipt-printer" | sudo tee /etc/sudoers.d/receipt-printer >/dev/null && sudo chmod 440 /etc/sudoers.d/receipt-printer && sudo visudo -c'
echo
echo "끝났어요. 이제 '서버업데이트.command' 를 더블클릭하면 됩니다."
read -p "엔터를 누르면 닫혀요"
