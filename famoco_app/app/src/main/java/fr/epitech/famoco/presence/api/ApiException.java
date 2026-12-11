package fr.epitech.famoco.presence.api;

/** Erreur d'appel à famoco_api. getMessage() est toujours un texte lisible par l'utilisateur. */
public final class ApiException extends Exception {
    public enum Kind { NETWORK, TIMEOUT, HTTP, INVALID_RESPONSE }

    public final Kind kind;
    public final int status;       // code HTTP, 0 hors erreur HTTP
    public final String serverDetail;

    public ApiException(Kind kind, int status, String serverDetail) {
        super(ErrorMessages.forError(kind, status, serverDetail));
        this.kind = kind;
        this.status = status;
        this.serverDetail = serverDetail;
    }
}
