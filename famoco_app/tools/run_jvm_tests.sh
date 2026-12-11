#!/usr/bin/env bash
# Tests JVM de l'app sans Gradle (même sources que app/src/test et app/src/testDebug).
# Le code testé (api/, logic/, reader/CardIds, reader/CardReader, MockCardReader) ne dépend pas d'Android :
# il est compilé ici SANS android.jar, ce qui le prouve. org.json = implémentation d'Android (paquet Debian).
# Usage : tools/run_jvm_tests.sh [URL_API [JETON_TERMINAL_1 [JETON_TERMINAL_3]]]   (URL fournie -> test d'appel complet contre l'API réelle)
#   Jeton du Famoco 1 : python -m scripts.device_token issue 1 (ou variable FAMOCO_DEVICE_TOKEN).
# Prérequis : sudo apt install default-jdk junit4 libandroid-json-org-java
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/build/jvm-tests"
CP="${JUNIT_JAR:-/usr/share/java/junit4.jar}:${HAMCREST_JAR:-/usr/share/java/hamcrest-core.jar}:${JSON_JAR:-/usr/share/java/json-android.jar}"
MAIN="$ROOT/app/src/main/java/fr/epitech/famoco/presence"
rm -rf "$OUT" && mkdir -p "$OUT"
{
    find "$MAIN/api" "$MAIN/logic" -name '*.java'
    echo "$MAIN/reader/CardIds.java"
    echo "$MAIN/reader/CardReader.java"
    echo "$ROOT/app/src/debug/java/fr/epitech/famoco/presence/MockCardReader.java"
    find "$ROOT/app/src/test/java" "$ROOT/app/src/testDebug/java" -name '*.java'
} > "$OUT/sources.txt"
javac -encoding UTF-8 -source 1.8 -target 1.8 -Xlint:-options -cp "$CP" -d "$OUT" @"$OUT/sources.txt"
CLASSES=$(cd "$OUT" && find . -name '*Test.class' | sed 's#^\./##; s#\.class$##; s#/#.#g' | sort)
PROPS=(); [[ -n "${1:-}" ]] && PROPS=(-Dfamoco.api.url="$1")
TOKEN="${2:-${FAMOCO_DEVICE_TOKEN:-}}"; [[ -n "$TOKEN" ]] && PROPS+=(-Dfamoco.device.token="$TOKEN")
TOKEN3="${3:-${FAMOCO_DEVICE_TOKEN_3:-}}"; [[ -n "$TOKEN3" ]] && PROPS+=(-Dfamoco.device.token3="$TOKEN3")  # v4 : Famoco 3 (A102)
java "${PROPS[@]}" -cp "$OUT:$CP" org.junit.runner.JUnitCore $CLASSES
