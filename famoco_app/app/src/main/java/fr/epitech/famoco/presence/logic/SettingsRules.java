package fr.epitech.famoco.presence.logic;

/**
 * Règles de sécurité des réglages du terminal (Java pur, testé sur JVM). Le terminal est posé dans une salle : il faut
 * supposer qu'un étudiant finira par ouvrir ses réglages.
 * <ul>
 * <li>le jeton enregistré n'est JAMAIS envoyé à une nouvelle adresse : sinon il suffirait de remplacer l'adresse du
 * serveur par la sienne et d'appuyer sur TESTER pour recevoir le jeton du terminal ;</li>
 * <li>HTTPS obligatoire hors build de développement (sans TLS, jeton et numéros de carte circulent en clair) ;</li>
 * <li>code d'accès obligatoire hors build de développement.</li>
 * </ul>
 */
public final class SettingsRules {
    public static final int MIN_PIN_LENGTH = 6;

    private SettingsRules() {
    }

    /** null si l'adresse est acceptable, sinon le message à afficher. */
    public static String checkUrl(String url, boolean cleartextAllowed) {
        String u = url == null ? "" : url.trim();
        if (u.startsWith("https://") && u.length() > "https://".length()) return null;
        if (u.startsWith("http://") && u.length() > "http://".length()) {
            return cleartextAllowed ? null
                    : "HTTPS obligatoire : l'adresse du serveur doit commencer par https:// (sans TLS, le jeton du "
                    + "terminal et les numéros de carte circulent en clair sur le réseau).";
        }
        return "Adresse du serveur invalide : elle doit commencer par https://.";
    }

    /**
     * Jeton à enregistrer. Champ vide = garder le jeton déjà enregistré, SEULEMENT si l'adresse du serveur n'a pas
     * changé. Renvoie null s'il faut ressaisir le jeton (adresse modifiée).
     */
    public static String resolveToken(String storedUrl, String storedToken, String newUrl, String typedToken) {
        String typed = typedToken == null ? "" : typedToken.trim();
        if (!typed.isEmpty()) return typed;
        if (storedToken == null || storedToken.trim().isEmpty()) return "";
        return normalize(storedUrl).equals(normalize(newUrl)) ? storedToken.trim() : null;
    }

    /** null si le code d'accès convient, sinon le message à afficher. */
    public static String checkPin(String pin, boolean required) {
        String p = pin == null ? "" : pin.trim();
        if (p.isEmpty() && !required) return null;
        if (p.length() < MIN_PIN_LENGTH || !p.matches("[0-9]+")) {
            return "Code d'accès aux réglages obligatoire : " + MIN_PIN_LENGTH + " chiffres minimum.";
        }
        return null;
    }

    static String normalize(String url) {
        String u = url == null ? "" : url.trim();
        while (u.endsWith("/")) u = u.substring(0, u.length() - 1);
        return u;
    }
}
