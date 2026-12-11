package fr.epitech.famoco.presence;

import org.json.JSONObject;
import org.junit.Test;

import fr.epitech.famoco.presence.api.JsonParser;
import fr.epitech.famoco.presence.api.Models;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/** v6 : connexion automatique en attente du QR-code du responsable (QR_START_REQUIRED). */
public class V6QrStartTest {
    @Test
    public void waitingForTheResponsibleQrCode() throws Exception {
        Models.AutoConnect a = JsonParser.autoConnect(new JSONObject("{\"status\":\"qr_required\","
                + "\"message\":\"En attente du responsable : l'appel de « A » s'ouvre dès qu'il a scanné le QR-code reçu par e-mail.\","
                + "\"session\":null,\"next_activity\":{\"id\":1,\"nom\":\"A\",\"starts_at\":\"2026-10-05T05:00:00Z\","
                + "\"ends_at\":\"2026-10-05T07:00:00Z\"},\"connect_at\":null}"));
        assertTrue(a.waitsForQrCode());
        assertFalse(a.needsBadge());
        assertFalse(a.hasSession());   // aucune carte n'est lue tant que l'appel n'est pas ouvert
        assertEquals("A", a.nextActivityNom);
    }

    @Test
    public void otherStatusesAreNotQrWaits() throws Exception {
        for (String status : new String[]{"started", "joined", "already_in_session", "badge_required", "none"}) {
            Models.AutoConnect a = JsonParser.autoConnect(new JSONObject("{\"status\":\"" + status + "\",\"message\":\"m\","
                    + "\"session\":null,\"next_activity\":null,\"connect_at\":null}"));
            assertFalse(status, a.waitsForQrCode());
        }
    }
}
