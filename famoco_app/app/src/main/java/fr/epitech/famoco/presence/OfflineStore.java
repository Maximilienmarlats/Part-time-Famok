package fr.epitech.famoco.presence;

import android.content.Context;
import android.content.SharedPreferences;

import java.util.List;

import fr.epitech.famoco.presence.logic.OfflineFlush;
import fr.epitech.famoco.presence.logic.OfflineQueue;

/**
 * File des scans hors ligne, conservée dans les SharedPreferences privées : elle survit à la fermeture de
 * l'application et au redémarrage du terminal. Chaque opération relit et réécrit la file sous un même verrou
 * (appelée depuis le thread UI comme depuis le thread réseau).
 */
public final class OfflineStore {
    private static final String PREFS = "famoco_offline";
    private static final String KEY = "queue";
    private static final Object LOCK = new Object();

    private OfflineStore() {
    }

    private static SharedPreferences prefs(Context context) {
        return context.getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    private static OfflineQueue load(Context context) {
        return OfflineQueue.decode(prefs(context).getString(KEY, null));
    }

    private static void save(Context context, OfflineQueue queue) {
        prefs(context).edit().putString(KEY, queue.encode()).commit(); // commit : écrit avant de rendre la main
    }

    public static boolean add(Context context, int sessionId, String cardId, long readAtMillis) {
        synchronized (LOCK) {
            OfflineQueue queue = load(context);
            boolean added = queue.add(sessionId, cardId, readAtMillis);
            if (added) save(context, queue);
            return added;
        }
    }

    public static boolean contains(Context context, int sessionId, String cardId) {
        synchronized (LOCK) {
            return load(context).contains(sessionId, cardId);
        }
    }

    public static List<OfflineQueue.Entry> snapshot(Context context) {
        synchronized (LOCK) {
            return load(context).snapshot();
        }
    }

    public static void remove(Context context, OfflineQueue.Entry entry) {
        synchronized (LOCK) {
            OfflineQueue queue = load(context);
            queue.remove(entry);
            save(context, queue);
        }
    }

    /** Vue de la file pour OfflineFlush. */
    public static OfflineFlush.Store asStore(Context context) {
        final Context app = context.getApplicationContext();
        return new OfflineFlush.Store() {
            @Override
            public List<OfflineQueue.Entry> snapshot() {
                return OfflineStore.snapshot(app);
            }

            @Override
            public void remove(OfflineQueue.Entry entry) {
                OfflineStore.remove(app, entry);
            }
        };
    }

    public static int size(Context context) {
        synchronized (LOCK) {
            return load(context).size();
        }
    }

    public static int sizeFor(Context context, int sessionId) {
        synchronized (LOCK) {
            return load(context).sizeFor(sessionId);
        }
    }
}
