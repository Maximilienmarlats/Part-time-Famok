package fr.epitech.famoco.presence.reader;

/**
 * Source d'identifiants de cartes. Le reste de l'application ne connaît que cette interface :
 * lecteur NFC Android, lecteur simulé (build debug) ou futur lecteur basé sur un SDK Famoco.
 */
public interface CardReader {

    interface Listener {
        /** Appelé sur le thread UI avec l'identifiant de la carte (jamais vide). */
        void onCardDetected(String cardId);

        /** Appelé sur le thread UI : message lisible si le lecteur est inutilisable, null s'il est prêt. */
        void onReaderStatus(String problem);
    }

    /** À appeler dans onResume. */
    void start(Listener listener);

    /** À appeler dans onPause. */
    void stop();
}
