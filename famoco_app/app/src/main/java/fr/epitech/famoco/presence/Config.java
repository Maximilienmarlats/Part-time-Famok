package fr.epitech.famoco.presence;

import android.content.Context;
import android.content.SharedPreferences;

import fr.epitech.famoco.presence.api.ApiClient;
import fr.epitech.famoco.presence.logic.PinGuard;
import fr.epitech.famoco.presence.logic.SettingsRules;

/**
 * Réglages du terminal, saisis sur l'appareil et stockés dans ses SharedPreferences privées.
 * Rien de tout cela n'est dans le code source : ni adresse, ni identifiant, ni jeton, ni IMEI.
 */
public final class Config {
    private static final String PREFS = "famoco_presence";

    public final String serverUrl;
    public final int famocoId;
    public final String deviceToken;
    public final String adminPin;

    public Config(String serverUrl, int famocoId, String deviceToken, String adminPin) {
        String url = serverUrl == null ? "" : serverUrl.trim();
        while (url.endsWith("/")) url = url.substring(0, url.length() - 1);
        this.serverUrl = url;
        this.famocoId = famocoId;
        this.deviceToken = deviceToken == null ? "" : deviceToken.trim();
        this.adminPin = adminPin == null ? "" : adminPin.trim();
    }

    /** Hors build de développement, une adresse http:// n'est pas acceptée (HTTPS obligatoire : voir SettingsRules). */
    public boolean isComplete() {
        return famocoId > 0 && SettingsRules.checkUrl(serverUrl, DebugTools.ENABLED) == null;
    }

    public ApiClient api() {
        return new ApiClient(serverUrl, famocoId, deviceToken);
    }

    public static Config load(Context context) {
        SharedPreferences p = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        return new Config(p.getString("server_url", ""), p.getInt("famoco_id", 0),
                p.getString("device_token", ""), p.getString("admin_pin", ""));
    }

    public void save(Context context) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                .putString("server_url", serverUrl)
                .putInt("famoco_id", famocoId)
                .putString("device_token", deviceToken)
                .putString("admin_pin", adminPin)
                .apply();
    }

    /** Essais du code d'accès (survit au redémarrage de l'application : relancer ne remet pas le compteur à zéro). */
    public static PinGuard pinGuard(Context context) {
        SharedPreferences p = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        return new PinGuard(p.getInt("pin_failures", 0), p.getLong("pin_locked_until", 0L));
    }

    public static void savePinGuard(Context context, PinGuard guard) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                .putInt("pin_failures", guard.failures)
                .putLong("pin_locked_until", guard.lockedUntil)
                .apply();
    }
}
