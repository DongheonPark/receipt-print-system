거래명세서 인쇄 서버 (라즈베리파이)

1) 설치
   sudo apt install -y python3-flask python3-openpyxl poppler-utils
2) 폴더를 /home/pi/receipt-server 에 복사 (template.xlsx, app.py, static/ 포함)
3) 시험 실행 (인쇄 없이): DRY_RUN=1 python3 app.py
   실제 인쇄:           python3 app.py
4) 접속: 같은 네트워크 브라우저에서 http://192.168.0.10:8080
5) 자동 시작
   sudo cp receipt-printer.service /etc/systemd/system/
   sudo systemctl daemon-reload && sudo systemctl enable --now receipt-printer
   (로그: journalctl -u receipt-printer -f)
환경변수: PRINTER_NAME(G2910) PRINT_OPTIONS("-o media=A4") PORT(8080) DRY_RUN=1


[구글 드라이브 백업]
- backup.sh : history.json 을 드라이브 'receipt-backup' 폴더로 올림 (history_latest.json + 날짜별 사본)
- 날짜별 사본은 최근 90일치만 보관 (그 이전은 자동으로 지움)
- receipt-backup.timer : 매일 새벽 5시(한국 시간) 실행. 파이가 꺼져 있었다면 켜진 직후 실행
- backup-setup.sh : 처음 한 번 설정 (Mac 의 백업설정.command 가 실행해 줌)
- 직접 시험: bash ~/receipt-server/backup.sh
- 되돌리기: 드라이브의 history_날짜.json 을 받아 ~/receipt-server/data/history.json 으로 교체 후 서버 재시작

[수기 명세서]
- 홈 허브의 '수기 명세서' 타일 → 장수를 정하고 인쇄. A4 가로 한 장에 양식 2개(가운데 점선)가 나옵니다.
- 양식 파일: forms/handwritten.pdf (한글에서 PDF로 저장한 원본 1장), forms/handwritten_2up.pdf (2개 배치본, 서버가 쓰는 파일)
- 양식이 바뀌면: 새 PDF 를 forms/handwritten.pdf 로 바꾸고  python3 forms/make-2up.py  (Pi 에서는 sudo apt install python3-pypdf 필요)
  → 인쇄용 PDF 가 다시 만들어집니다.
- 인쇄 옵션은 forms/print_options.txt (거래명세서 설정과 별개).
