# Famoco Appel — application terminal (partie 3)

Application Android (Java, API 23) pour faire l'appel d'une activité sur un **Famoco FX200** en scannant les cartes étudiantes.

- Documentation complète : [`../docs/FAMOCO_APP.md`](../docs/FAMOCO_APP.md) (compatibilité, écrans, lecteur, erreurs, installation).
- Compiler : Android Studio (*Build APK*) ou `tools/build_apk.sh debug|release` (outils du SDK + plateforme android-23).
- Tester sans terminal : build **debug** + émulateur, panneau « SIMULER LE SCAN » ; tests JVM : `tools/run_jvm_tests.sh [URL_API]`.
- Lecteur de production : `app/src/main/java/.../reader/CardReaders.java` (seul endroit à modifier pour brancher un autre lecteur).
