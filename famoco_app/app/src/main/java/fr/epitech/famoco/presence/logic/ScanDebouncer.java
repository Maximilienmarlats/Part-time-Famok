package fr.epitech.famoco.presence.logic;

/**
 * Ignore la même carte présentée à nouveau dans un court délai (carte laissée sur l'antenne).
 * Ce n'est qu'un confort : l'API garantit de toute façon qu'un double scan ne crée pas deux présences.
 */
public final class ScanDebouncer {
    private final long windowMs;
    private String lastCard;
    private long lastAt;

    public ScanDebouncer(long windowMs) {
        this.windowMs = windowMs;
    }

    /** true si la carte doit être envoyée au serveur. */
    public synchronized boolean accept(String cardId, long nowMs) {
        if (cardId == null) return false;
        if (cardId.equals(lastCard) && nowMs - lastAt < windowMs) return false;
        lastCard = cardId;
        lastAt = nowMs;
        return true;
    }

    /** Après une erreur réseau : autoriser une nouvelle tentative immédiate avec la même carte. */
    public synchronized void forget() {
        lastCard = null;
    }
}
