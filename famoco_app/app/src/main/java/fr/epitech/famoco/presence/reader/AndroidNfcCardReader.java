package fr.epitech.famoco.presence.reader;

import android.app.Activity;
import android.app.PendingIntent;
import android.content.Intent;
import android.nfc.NfcAdapter;
import android.nfc.Tag;

/**
 * Lecteur utilisant l'API NFC standard d'Android (android.nfc, disponible depuis API 10).
 *
 * C'est l'API utilisée par la documentation développeur Famoco (NfcAdapter, Tag, onNewIntent).
 * Mécanisme : "foreground dispatch" sans filtre -> toute carte présentée pendant que l'écran
 * d'appel est au premier plan arrive dans onNewIntent de cette activité.
 *
 * Ce lecteur renvoie l'UID de la carte. À valider sur FX200 avec les vraies cartes étudiantes :
 * si EPITECH identifie les cartes autrement que par l'UID, voir docs/FAMOCO_APP.md.
 */
public final class AndroidNfcCardReader implements IntentCardReader {
    private final Activity activity;
    private NfcAdapter adapter;
    private Listener listener;
    private boolean dispatching;

    public AndroidNfcCardReader(Activity activity) {
        this.activity = activity;
    }

    @Override
    public void start(Listener listener) {
        this.listener = listener;
        adapter = NfcAdapter.getDefaultAdapter(activity);
        if (adapter == null) {
            listener.onReaderStatus("Ce terminal n'a pas de lecteur NFC.");
            return;
        }
        if (!adapter.isEnabled()) {
            listener.onReaderStatus("Le NFC est désactivé dans les paramètres du terminal.");
            return;
        }
        Intent intent = new Intent(activity, activity.getClass()).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent pending = PendingIntent.getActivity(activity, 0, intent, 0);
        adapter.enableForegroundDispatch(activity, pending, null, null); // null, null = toutes les cartes
        dispatching = true;
        listener.onReaderStatus(null);
    }

    @Override
    public void stop() {
        if (adapter != null && dispatching) {
            try {
                adapter.disableForegroundDispatch(activity);
            } catch (IllegalStateException ignored) {
                // l'activité n'est déjà plus au premier plan
            }
        }
        dispatching = false;
    }

    @Override
    public boolean handleIntent(Intent intent) {
        if (intent == null || listener == null) return false;
        String action = intent.getAction();
        if (!NfcAdapter.ACTION_TAG_DISCOVERED.equals(action)
                && !NfcAdapter.ACTION_TECH_DISCOVERED.equals(action)
                && !NfcAdapter.ACTION_NDEF_DISCOVERED.equals(action)) {
            return false;
        }
        Tag tag = intent.getParcelableExtra(NfcAdapter.EXTRA_TAG);
        String cardId = tag == null ? null : CardIds.fromUid(tag.getId());
        if (cardId == null) {
            listener.onReaderStatus("Carte illisible, présentez-la de nouveau.");
            return true;
        }
        listener.onCardDetected(cardId);
        return true;
    }
}
