package fr.epitech.famoco.presence.reader;

import java.util.Locale;

/** Mise en forme des identifiants de carte. Classe Java pure (testée sur JVM). */
public final class CardIds {
    private CardIds() {
    }

    /** UID NFC -> hexadécimal majuscule sans séparateur, ex. {0x04, 0xA1} -> "04A1". */
    public static String fromUid(byte[] uid) {
        if (uid == null || uid.length == 0) return null;
        StringBuilder out = new StringBuilder(uid.length * 2);
        for (byte b : uid) out.append(String.format(Locale.US, "%02X", b & 0xFF));
        return out.toString();
    }

    /** Saisie manuelle (mode debug) : espaces retirés aux extrémités, casse conservée. Null si vide. */
    public static String normalize(String typed) {
        if (typed == null) return null;
        String value = typed.trim();
        return value.isEmpty() ? null : value;
    }
}
