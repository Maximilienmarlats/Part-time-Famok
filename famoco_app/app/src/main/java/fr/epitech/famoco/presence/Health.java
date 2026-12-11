package fr.epitech.famoco.presence;

import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.nfc.NfcAdapter;
import android.os.BatteryManager;
import android.os.SystemClock;

import fr.epitech.famoco.presence.api.ApiClient;
import fr.epitech.famoco.presence.api.ApiException;

/**
 * Santé du terminal pour l'admin (v4) : batterie, en charge, NFC activé, version de l'application.
 * Envoyée au plus toutes les 5 minutes, sur le thread réseau ; un échec est ignoré (prochain essai au tour suivant).
 * Aucune donnée personnelle, aucun identifiant matériel (ni IMEI ni numéro de série).
 */
public final class Health {
    private static final long EVERY_MS = 5 * 60 * 1000L;
    private static long lastSent = -EVERY_MS;

    private Health() {
    }

    /** Bloquant : à appeler hors du thread UI. */
    public static void maybeSend(Context context, ApiClient api) {
        long now = SystemClock.elapsedRealtime();
        synchronized (Health.class) {
            if (now - lastSent < EVERY_MS) return;
            lastSent = now;
        }
        Context app = context.getApplicationContext();
        int battery = -1;
        boolean charging = false;
        Intent status = app.registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED)); // diffusion persistante
        if (status != null) {
            int level = status.getIntExtra(BatteryManager.EXTRA_LEVEL, -1);
            int scale = status.getIntExtra(BatteryManager.EXTRA_SCALE, -1);
            if (level >= 0 && scale > 0) battery = Math.round(level * 100f / scale);
            int plugged = status.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0);
            charging = plugged != 0;
        }
        NfcAdapter nfc = NfcAdapter.getDefaultAdapter(app);
        boolean nfcEnabled = nfc != null && nfc.isEnabled();
        String version = "";
        try {
            version = app.getPackageManager().getPackageInfo(app.getPackageName(), 0).versionName;
        } catch (PackageManager.NameNotFoundException ignored) {
            // impossible pour notre propre paquet
        }
        try {
            api.heartbeat(battery, charging, nfcEnabled, version);
        } catch (ApiException e) {
            synchronized (Health.class) {
                lastSent = now - EVERY_MS + 60 * 1000L; // réessai dans une minute
            }
        }
    }
}
