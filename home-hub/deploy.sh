#!/bin/bash
# 토스 프론트에 홈 허브를 빌드해서 설치하고 실행한다.
# 토스 프론트에서 무선 디버깅만 켜 두면 주소와 포트를 몰라도 자동으로 찾는다.
# (보안상 adb tcpip 5555 같은 고정 포트는 쓰지 않는다. 쓰지 않을 때는 무선 디버깅을 꺼 둔다)
cd "$(dirname "$0")"

# 연결된(device 상태인) 기기의 이름을 하나 찾는다. 무선 디버깅이 켜져 있으면 포트를 몰라도 자동으로 보인다.
find_device() { adb devices | awk '$2 == "device" { print $1; exit }'; }

try_connect() {
  for i in 1 2 3 4 5 6 7 8; do
    SERIAL="$(find_device)"
    [ -n "$SERIAL" ] && return 0
    sleep 1
  done
  return 1
}

restart_adb() {
  echo "연결을 새로 잡아볼게요 (adb 다시 시작)..."
  adb kill-server > /dev/null 2>&1
  sleep 1
  adb start-server > /dev/null 2>&1
  sleep 2
}

# 기기가 보이고, 실제로 명령에 응답하는지까지 확인한다 (보이는데 응답이 없는 '죽은 연결'을 걸러낸다)
connect_ok() {
  SERIAL=""
  try_connect || return 1
  adb -s "$SERIAL" shell true > /dev/null 2>&1
}

if ! connect_ok; then
  restart_adb
  connect_ok
fi

if [ -z "$SERIAL" ] || ! adb -s "$SERIAL" shell true > /dev/null 2>&1; then
  echo "토스 프론트에 연결하지 못했어요."
  echo "토스 프론트: 설정 → 개발자 옵션 → 무선 디버깅을 껐다가 다시 켜고, 같은 와이파이인지 확인한 뒤 다시 실행해 주세요."
  exit 1
fi

echo "연결된 기기: $SERIAL"
export ANDROID_SERIAL="$SERIAL"
if ! ./gradlew installDebug -q; then
  # 설치 도중 연결이 끊긴 경우: 한 번 새로 잡고 다시 시도
  restart_adb
  connect_ok || { echo "다시 연결하지 못했어요. 무선 디버깅을 껐다 켜 주세요."; exit 1; }
  export ANDROID_SERIAL="$SERIAL"
  ./gradlew installDebug -q || { echo "설치에 실패했어요."; exit 1; }
fi
adb shell am start -n app.homehub.launcher/.MainActivity > /dev/null
echo "설치하고 실행했어요."
