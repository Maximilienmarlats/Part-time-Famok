package fr.epitech.famoco.presence;

import android.app.Activity;
import android.view.ViewGroup;

import fr.epitech.famoco.presence.reader.CardReader;
import fr.epitech.famoco.presence.reader.CardReaders;

/**
 * VERSION RELEASE (src/release) : aucun simulateur, aucune adresse par défaut, aucun panneau.
 * Même signature que la version debug pour que le code commun ne change pas.
 */
public final class DebugTools {
    public static final boolean ENABLED = false;

    private DebugTools() {
    }

    public static CardReader createCardReader(Activity activity) {
        return CardReaders.production(activity);
    }

    public static String defaultServerUrl() {
        return "";
    }

    public static void attachPanel(Activity activity, ViewGroup container, CardReader reader) {
        // rien en production
    }
}
