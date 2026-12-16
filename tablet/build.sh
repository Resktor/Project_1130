#!/bin/sh
set -eu
cd "$(dirname "$0")"
export ANDROID_HOME="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
export JAVA_HOME="${JAVA_HOME:-/Applications/Android Studio.app/Contents/jbr/Contents/Home}"
(cd ../frontend && npm run build)
../backend/.venv/bin/python pack.py
wrapper=../../ubtrobot_sdk_20260916_V1.1.7/robot_sdk_V1.1.7/gradlew
if [ ! -x "$wrapper" ]; then
  wrapper=gradle
fi
exec "${GRADLE_BIN:-$wrapper}" --console=plain "$@"
