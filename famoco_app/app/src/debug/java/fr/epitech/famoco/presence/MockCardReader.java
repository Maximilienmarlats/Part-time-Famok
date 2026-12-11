package fr.epitech.famoco.presence;

import fr.epitech.famoco.presence.reader.CardIds;
import fr.epitech.famoco.presence.reader.CardReader;

/**
 * Lecteur simulé (build debug uniquement) : permet de faire un appel complet sans Famoco ni carte,
 * par exemple sur un émulateur Android. N'existe pas dans l'APK release.
 */
public final class MockCardReader implements CardReader {
    private Listener listener;
    private boolean running;

    @Override
    public void start(Listener listener) {
        this.listener = listener;
        running = true;
    }

    @Override
    public void stop() {
        running = false;
    }

    public boolean isRunning() {
        return running;
    }

    /** Simule la présentation d'une carte. Renvoie false si le lecteur est arrêté ou l'identifiant vide. */
    public boolean simulate(String typedCardId) {
        String cardId = CardIds.normalize(typedCardId);
        if (!running || listener == null || cardId == null) return false;
        listener.onCardDetected(cardId);
        return true;
    }
}
