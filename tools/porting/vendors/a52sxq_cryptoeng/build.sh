#!/usr/bin/env bash
# Rebuilds smali/ from src/ (javac -> d8 -> apktool/baksmali).
# The port copies smali/ into oplus-services.jar; commit both after a change.
#
# Needs: javac, an Android SDK (ANDROID_HOME or ~/Library/Android/sdk) with
# platforms/android-34 and build-tools >= 34, and apktool.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
sdk="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
android_jar="$sdk/platforms/android-34/android.jar"
d8="$(ls -d "$sdk"/build-tools/*/d8 | sort -V | tail -1)"
[ -f "$android_jar" ] || { echo "missing $android_jar" >&2; exit 1; }
[ -x "$d8" ] || { echo "missing d8 in $sdk/build-tools" >&2; exit 1; }

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

mkdir -p "$work/classes"
javac --release 11 -Xlint:-options -cp "$android_jar" -d "$work/classes" \
    $(find "$here/src" -name '*.java')
"$d8" --min-api 34 --output "$work" $(find "$work/classes" -name '*.class')
(cd "$work" && zip -q out.jar classes.dex)
apktool d -q -f "$work/out.jar" -o "$work/decoded" >/dev/null

rm -rf "$here/smali"
mkdir -p "$here/smali"
cp -R "$work/decoded/smali/." "$here/smali/"
# Keep the stand-alone test jar next to it (app_process live testing).
cp "$work/out.jar" "$here/a52sxq_cryptoeng_test.jar"
find "$here/smali" -name '*.smali' | sed "s|$here/||" | sort
