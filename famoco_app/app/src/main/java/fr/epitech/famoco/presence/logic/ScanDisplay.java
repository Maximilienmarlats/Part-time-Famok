package fr.epitech.famoco.presence.logic;

/** Résultat de scan (statut de l'API) -> type d'affichage. */
public final class ScanDisplay {
    public enum Kind { ACCEPTED, ALREADY_SCANNED, NOT_REGISTERED, UNKNOWN_CARD, SESSION_CLOSED }

    private ScanDisplay() {
    }

    public static Kind of(String status) {
        if ("accepted".equals(status)) return Kind.ACCEPTED;
        if ("already_scanned".equals(status)) return Kind.ALREADY_SCANNED;
        if ("not_registered".equals(status)) return Kind.NOT_REGISTERED;
        if ("session_closed".equals(status)) return Kind.SESSION_CLOSED;
        return Kind.UNKNOWN_CARD; // statut inconnu : jamais affiché comme une validation
    }

    public static boolean isSuccess(Kind kind) {
        return kind == Kind.ACCEPTED;
    }
}
