package fr.epitech.famoco.presence.reader;

import android.app.Activity;

/**
 * SEUL endroit qui choisit le lecteur de production.
 *
 * Pour brancher un lecteur basé sur un SDK Famoco (ex. lecture sécurisée via le SAM),
 * créer une classe qui implémente CardReader (ou IntentCardReader) et la renvoyer ici.
 * Voir docs/FAMOCO_APP.md, section « Remplacer le lecteur ».
 */
public final class CardReaders {
    private CardReaders() {
    }

    public static CardReader production(Activity activity) {
        return new AndroidNfcCardReader(activity);
    }
}
