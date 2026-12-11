package fr.epitech.famoco.presence.reader;

import android.content.Intent;

/** Lecteur qui reçoit les cartes via l'Intent de l'activité (dispatch NFC Android, onNewIntent). */
public interface IntentCardReader extends CardReader {
    /** Renvoie true si l'Intent contenait une carte et a été traité. */
    boolean handleIntent(Intent intent);
}
