#!/usr/bin/env bash
# Construit l'APK SANS Gradle, avec les outils du SDK Android et la plateforme android-23 (Android 6.0).
# Sert de vérification : tout le code est compilé contre l'API réelle du FX200 ; un appel à une API
# plus récente ne compile pas. Android Studio / Gradle reste la voie normale (voir docs/FAMOCO_APP.md).
#
# Usage : tools/build_apk.sh [debug|release]
# Prérequis (Ubuntu/Debian) : sudo apt install aapt dalvik-exchange zipalign apksigner android-sdk-platform-23 default-jdk
# Release : KEYSTORE, KEYSTORE_PASSWORD, KEY_ALIAS, KEY_PASSWORD doivent être définis (keystore hors du dépôt).
set -euo pipefail

VARIANT="${1:-debug}"
[[ "$VARIANT" == debug || "$VARIANT" == release ]] || { echo "Variante inconnue : $VARIANT" >&2; exit 2; }
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ANDROID_JAR="${ANDROID_JAR:-/usr/lib/android-sdk/platforms/android-23/android.jar}"
DX="$(command -v dalvik-exchange || command -v dx)"
OUT="$ROOT/build/manual/$VARIANT"
PKG=fr.epitech.famoco.presence
APP_ID=$PKG; [[ "$VARIANT" == debug ]] && APP_ID=$PKG.debug
VERSION_CODE=4; VERSION_NAME=0.4.0

[[ -f "$ANDROID_JAR" ]] || { echo "Plateforme Android 23 introuvable : $ANDROID_JAR" >&2; exit 1; }
rm -rf "$OUT" && mkdir -p "$OUT/gen" "$OUT/classes"

# 1. Manifeste : Gradle fournit package/version ; ici on les injecte dans une copie.
sed "s#<manifest xmlns:android=\"http://schemas.android.com/apk/res/android\">#<manifest xmlns:android=\"http://schemas.android.com/apk/res/android\" package=\"$PKG\" android:versionCode=\"$VERSION_CODE\" android:versionName=\"$VERSION_NAME\">#" \
    "$ROOT/app/src/main/AndroidManifest.xml" > "$OUT/AndroidManifest.xml"
grep -q "package=\"$PKG\"" "$OUT/AndroidManifest.xml" || { echo "Injection du package impossible" >&2; exit 1; }

# 2. Ressources -> R.java + archive de ressources.
DEBUG_FLAG=(); [[ "$VARIANT" == debug ]] && DEBUG_FLAG=(--debug-mode)
aapt package -f -m "${DEBUG_FLAG[@]}" -J "$OUT/gen" -M "$OUT/AndroidManifest.xml" -S "$ROOT/app/src/main/res" \
    -I "$ANDROID_JAR" --min-sdk-version 23 --target-sdk-version 23 \
    --rename-manifest-package "$APP_ID" --custom-package "$PKG" -F "$OUT/app-unsigned.apk"

# 3. Java -> classes, contre android-23 uniquement (src/main + src/<variante>).
find "$OUT/gen" "$ROOT/app/src/main/java" "$ROOT/app/src/$VARIANT/java" -name '*.java' > "$OUT/sources.txt"
javac -encoding UTF-8 -source 1.8 -target 1.8 -Xlint:-options -Xlint:deprecation -nowarn \
    -bootclasspath "$ANDROID_JAR" -d "$OUT/classes" @"$OUT/sources.txt"

# 4. Bytecode -> dex, ajouté à l'APK.
"$DX" --dex --min-sdk-version=23 --output="$OUT/classes.dex" "$OUT/classes"
(cd "$OUT" && aapt add -f app-unsigned.apk classes.dex >/dev/null)
zipalign -f -p 4 "$OUT/app-unsigned.apk" "$OUT/app-aligned.apk"

# 5. Signature.
FINAL="$OUT/famoco-appel-$VARIANT.apk"
if [[ "$VARIANT" == debug ]]; then
    KS="$ROOT/build/debug.keystore"   # généré localement, jamais commité (build/ est ignoré par Git)
    [[ -f "$KS" ]] || keytool -genkeypair -keystore "$KS" -storepass android -keypass android -alias androiddebugkey \
        -dname "CN=Android Debug,O=Android,C=US" -keyalg RSA -keysize 2048 -validity 10000 >/dev/null 2>&1
    apksigner sign --ks "$KS" --ks-pass pass:android --key-pass pass:android --ks-key-alias androiddebugkey --out "$FINAL" "$OUT/app-aligned.apk"
elif [[ -n "${KEYSTORE:-}" ]]; then
    apksigner sign --ks "$KEYSTORE" --ks-pass env:KEYSTORE_PASSWORD --key-pass env:KEY_PASSWORD \
        --ks-key-alias "${KEY_ALIAS:?KEY_ALIAS manquant}" --out "$FINAL" "$OUT/app-aligned.apk"
else
    cp "$OUT/app-aligned.apk" "$OUT/famoco-appel-release-unsigned.apk"
    echo "APK release NON signé : $OUT/famoco-appel-release-unsigned.apk (définir KEYSTORE… pour signer)"
    exit 0
fi
apksigner verify "$FINAL"
echo "APK : $FINAL"
