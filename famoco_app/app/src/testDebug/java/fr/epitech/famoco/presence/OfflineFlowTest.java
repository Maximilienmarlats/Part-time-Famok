package fr.epitech.famoco.presence;

import org.junit.Assume;
import org.junit.Before;
import org.junit.Test;

import java.util.List;
import java.util.TimeZone;

import fr.epitech.famoco.presence.api.ApiClient;
import fr.epitech.famoco.presence.api.Models;
import fr.epitech.famoco.presence.logic.OfflineFlush;
import fr.epitech.famoco.presence.logic.OfflineQueue;
import fr.epitech.famoco.presence.logic.Times;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

/**
 * v3, mode hors ligne contre la vraie API (données de démo neuves) : cartes gardées pendant une coupure,
 * renvoyées au retour du réseau, y compris après la fin de l'appel. Activité « Projet Web » (Alice inscrite).
 */
public class OfflineFlowTest {
    private ApiClient api;

    @Before
    public void requireServer() {
        String url = System.getProperty("famoco.api.url");
        Assume.assumeTrue("famoco.api.url non défini : test d'intégration ignoré", url != null);
        api = new ApiClient(url, 1, System.getProperty("famoco.device.token", ""));
    }

    /** File en mémoire : même contrat qu'OfflineStore sur l'appareil. */
    private static OfflineFlush.Store memory(final OfflineQueue queue) {
        return new OfflineFlush.Store() {
            @Override
            public List<OfflineQueue.Entry> snapshot() {
                return queue.snapshot();
            }

            @Override
            public void remove(OfflineQueue.Entry entry) {
                queue.remove(entry);
            }
        };
    }

    @Test
    public void cardsReadOfflineReachTheServerEvenAfterTheEndOfTheCall() throws Exception {
        String[] day = Times.dayWindow(Times.parse("2026-10-05T06:00:00Z"), 0, TimeZone.getTimeZone("Indian/Reunion"));
        Models.RoomActivity web = null;
        for (Models.RoomActivity a : api.activities(day[0], day[1])) if (a.nom.startsWith("Projet Web")) web = a;
        assertNotNull(web);
        Models.SessionState session = api.startSession(web.id);

        OfflineQueue queue = new OfflineQueue();
        long readAt = System.currentTimeMillis();
        assertTrue(queue.add(session.id, "DEMO-CARD-001", readAt));     // Alice, lue pendant la coupure
        assertTrue(queue.add(session.id, "CARTE-INCONNUE", readAt + 1000));

        // Réseau toujours coupé : rien n'est perdu.
        ApiClient unreachable = new ApiClient("http://127.0.0.1:9", 1, "x", 500, 500);
        OfflineFlush.Result down = OfflineFlush.run(unreachable, memory(queue), session.id);
        assertTrue(down.interrupted);
        assertEquals(2, queue.size());

        // Pendant ce temps, l'appel est terminé par un autre terminal : Alice est absente.
        assertEquals(1, api.close(session.id).counts.absent);

        // Le réseau revient : la lecture d'Alice (antérieure à la fin) est ajoutée, la carte inconnue refusée.
        OfflineFlush.Result back = OfflineFlush.run(api, memory(queue), session.id);
        assertFalse(back.interrupted);
        assertEquals(1, back.sent);
        assertEquals(1, back.refused);
        assertEquals(0, queue.size());
        Models.SessionState after = api.session(session.id);
        assertEquals(1, after.counts.present);
        assertEquals(0, after.counts.absent);
    }
}
