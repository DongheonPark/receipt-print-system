#!/bin/bash
# 라즈베리파이 서버 상태 확인 (더블클릭). 읽기만 하고 아무것도 바꾸지 않아요.
USER_NAME="pi"
HOSTS=("4B" "192.168.0.10")

echo "== 라즈베리파이 서버 상태 =="
echo

TARGET=""
for h in "${HOSTS[@]}"; do
  if ping -c 1 -W 2000 "$h" >/dev/null 2>&1; then TARGET="$h"; break; fi
done

if [ -z "$TARGET" ]; then
  echo "❌ 응답이 없어요. (4B, 192.168.0.10 모두 ping 실패)"
  echo "   - 전원/랜선/Wi-Fi를 확인하세요."
  echo "   - 켜져 있는데도 응답이 없으면 멈춘 것일 수 있어요. 자동 재부팅(watchdog)이"
  echo "     켜져 있으면 1~2분 뒤 스스로 다시 시작해요."
  echo
  read -n 1 -s -r -p "아무 키나 누르면 닫혀요."
  exit 1
fi

echo "✅ 응답 있음: $TARGET"
echo

ssh -o ConnectTimeout=8 -o BatchMode=yes "$USER_NAME@$TARGET" 'bash -s' <<'REMOTE'
echo "[가동 시간]  $(uptime -p)  (부팅: $(uptime -s))"
echo "[온도]       $(vcgencmd measure_temp 2>/dev/null | cut -d= -f2)"

th=$(vcgencmd get_throttled 2>/dev/null | cut -d= -f2)
echo -n "[전원/과열]  $th  "
if [ "$th" = "0x0" ]; then
  echo "(정상)"
else
  v=$((th))
  msg=""
  (( v & 0x1 ))     && msg="$msg 지금 저전압;"
  (( v & 0x2 ))     && msg="$msg 지금 주파수 제한;"
  (( v & 0x4 ))     && msg="$msg 지금 성능 제한;"
  (( v & 0x8 ))     && msg="$msg 지금 과열 제한;"
  (( v & 0x10000 )) && msg="$msg 부팅 후 저전압 있었음;"
  (( v & 0x20000 )) && msg="$msg 부팅 후 주파수 제한 있었음;"
  (( v & 0x40000 )) && msg="$msg 부팅 후 성능 제한 있었음;"
  (( v & 0x80000 )) && msg="$msg 부팅 후 과열 제한 있었음;"
  echo "(주의:$msg 전원 어댑터를 점검하세요)"
fi

echo "[디스크]     $(df -h / | awk 'NR==2{print $3 " 사용 / " $2 " (" $5 ")"}')"
echo "[메모리]     $(free -h | awk 'NR==2{print $3 " 사용 / " $2}')"
echo "[CPU 부하]   $(cut -d' ' -f1-3 /proc/loadavg)  (코어 4개 기준, 4를 넘으면 과부하)"
echo

if ip -4 addr show eth0 2>/dev/null | grep -q 'inet '; then echo "[네트워크]   유선(eth0) 연결"; fi
if [ -x /usr/sbin/iw ] && /usr/sbin/iw dev wlan0 link 2>/dev/null | grep -q Connected; then
  echo "[네트워크]   Wi-Fi: $(/usr/sbin/iw dev wlan0 link | awk '/signal/{print "신호 " $2 " dBm"}')  절전: $(/usr/sbin/iw dev wlan0 get power_save 2>/dev/null | awk '{print $NF}')"
fi
echo "[전표 서버]  receipt-printer: $(systemctl is-active receipt-printer)"
echo "[프린터 큐]  $(lpstat -p G2910 2>/dev/null | head -1)"
echo "[백업 타이머] $(systemctl is-active receipt-backup.timer)  다음: $(systemctl list-timers receipt-backup.timer --no-legend 2>/dev/null | awk '{print $1, $2, $3}')"
if [ -f "$HOME/receipt-server/data/backup_status.json" ]; then
  echo "[최근 백업]  $(tr -d '\n' < "$HOME/receipt-server/data/backup_status.json" | cut -c1-160)"
fi
echo

echo "[자동 재부팅(watchdog)] $(systemctl show -p RuntimeWatchdogUSec | cut -d= -f2)"
if [ -d /var/log/journal ]; then echo "[로그 보존]  디스크에 저장 중"; else echo "[로그 보존]  ⚠ 재부팅하면 사라짐"; fi
echo
echo "[이번 부팅의 오류 로그 (최근 5줄)]"
journalctl -p err -b --no-pager 2>/dev/null | tail -5
REMOTE

rc=$?
if [ $rc -ne 0 ]; then
  echo
  echo "⚠ SSH 접속에 실패했어요 (코드 $rc). 서버는 켜져 있지만 로그인이 안 돼요."
  echo "   처음설정.command의 SSH 키 설정이 되어 있는지 확인하세요."
fi
echo
read -n 1 -s -r -p "아무 키나 누르면 닫혀요."
