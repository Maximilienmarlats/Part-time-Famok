package fr.epitech.famoco.presence.api;

/** Transforme une erreur technique en message compréhensible. Jamais d'exception brute à l'écran. */
public final class ErrorMessages {
    private ErrorMessages() {
    }

    public static String forError(ApiException.Kind kind, int status, String serverDetail) {
        switch (kind) {
            case TIMEOUT:
                return "Le serveur ne répond pas (délai dépassé).\nVérifiez la connexion réseau puis réessayez.";
            case NETWORK:
                return "Impossible de contacter le serveur.\nVérifiez la connexion réseau puis réessayez.";
            case INVALID_RESPONSE:
                return "Réponse du serveur invalide.\nVérifiez l'adresse du serveur dans les réglages.";
            default:
                break;
        }
        if (status >= 300 && status < 400) {
            return "Le serveur redirige vers une autre adresse.\nCorrigez l'adresse du serveur dans les réglages.";
        }
        if (status == 401) return "Terminal non autorisé.\nVérifiez le jeton du terminal dans les réglages.";
        if (status == 503) return "Le service EPITECH est indisponible.\nRéessayez dans un instant.";
        if (status >= 500) return "Le serveur a rencontré une erreur.\nRéessayez dans un instant.";
        if (serverDetail != null && !serverDetail.trim().isEmpty()) return serverDetail;
        if (status == 404) return "Élément introuvable sur le serveur.";
        return "Requête refusée par le serveur (" + status + ").";
    }
}
