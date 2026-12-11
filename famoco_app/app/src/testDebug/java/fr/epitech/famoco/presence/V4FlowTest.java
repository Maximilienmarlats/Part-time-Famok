package fr.epitech.famoco.presence;

import org.junit.Assume;
import org.junit.Before;
import org.junit.Test;

import java.util.TimeZone;

import fr.epitech.famoco.presence.api.ApiClient;
import fr.epitech.famoco.presence.api.ApiException;
import fr.epitech.famoco.presence.api.Models;
import fr.epitech.famoco.presence.logic.Times;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.fail;

/**
 * v4 contre la vraie API (bases de démo neuves, SUPERVISOR_BADGE_REQUIRED=false) : sans carte, sortie, santé.
 * Terminal Famoco 3 (salle A102), activité « Réseau » du 6 octobre (Lina id 3, Sam id 4) : indépendant des autres
 * tests d'intégration, qui utilisent la salle A101. Jeton : 3ᵉ argument de tools/run_jvm_tests.sh.
 */
public class V4FlowTest {
    private ApiClient api;

    @Before
    public void requireServer() {
        String url = System.getProperty("famoco.api.url");
        String token = System.getProperty("famoco.device.token3");
        Assume.assumeTrue("famoco.api.url ou jeton du Famoco 3 non défini : test d'intégration ignoré", url != null && token != null);
        api = new ApiClient(url, 3, token);
    }

    @Test
    public void manualPresenceExitScanAndHeartbeat() throws Exception {
        api.heartbeat(42, false, true, "0.3.0");
        String[] day = Times.dayWindow(Times.parse("2026-10-06T10:00:00Z"), 0, TimeZone.getTimeZone("Indian/Reunion"));
        Models.RoomActivity reseau = null;
        for (Models.RoomActivity a : api.activities(day[0], day[1])) if (a.nom.startsWith("Réseau")) reseau = a;
        assertNotNull(reseau);
        Models.SessionState session = api.startSession(reseau.id, null);
        assertFalse(session.badgeRequired);

        Models.ScanOutcome manual = api.manualPresence(session.id, 4, null); // Sam, carte oubliée
        assertEquals("accepted", manual.status);
        assertEquals("already_scanned", api.manualPresence(session.id, 4, null).status);
        try {
            api.manualPresence(session.id, 1, null); // Alice n'est pas dans la liste
            fail("404 attendu");
        } catch (ApiException e) {
            assertEquals(404, e.status);
        }
        assertEquals("exit_disabled", api.exitScan(session.id, "DEMO-CARD-004").status); // option non activée
        Models.SessionState after = api.session(session.id);
        String samMethod = null;
        for (Models.StudentRecord r : after.records) if (r.studentId == 4) samMethod = r.method;
        assertEquals("manual", samMethod);
        api.close(session.id, null);
    }
}
