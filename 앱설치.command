#!/bin/bash
# home-hub 앱을 빌드해서 토스 프론트에 설치하고 실행합니다.
cd "$(dirname "$0")"
[ -f ~/.zshrc ] && source ~/.zshrc 2>/dev/null
if [ ! -f home-hub/deploy.sh ]; then
  echo "이 파일과 같은 폴더에 home-hub 폴더가 있어야 해요."; read -p "엔터를 누르면 닫혀요"; exit 1
fi
chmod +x home-hub/deploy.sh home-hub/gradlew
home-hub/deploy.sh
read -p "엔터를 누르면 닫혀요"
