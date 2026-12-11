package fr.epitech.famoco.presence;

import org.junit.Assume;
import org.junit.Before;
import org.junit.Test;

import java.util.ArrayList;
import java.util.List;
import java.util.TimeZone;

import fr.epitech.famoco.presence.api.ApiClient;
import fr.epitech.famoco.presence.api.ApiException;
import fr.epitech.famoco.presence.api.Models;
import fr.epitech.famoco.presence.logic.Times;
import fr.epitech.famoco.presence.reader.CardReader;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * Appel complet SANS Famoco : lecteur simulé -> vrai ApiClient -> vraie API (données de démo).
 * Lancé seulement si -Dfamoco.api.url=http://localhost:8000 est fourni (bases de démo neuves).
 */
public class MockRollCallFlowTest {
    private ApiClient api;

    @Before
    public void requireServer() {
        String url = System.getProperty("famoco.api.url");
        Assume.assumeTrue("famoco.api.url non défini : test d'intégration ignoré", url != null);
        api = new ApiClient(url, 1, System.getProperty("famoco.device.token", ""));
    }

    @Test
    public void completeCallWithSimulatedCards() throws Exception {
        Models.FamocoInfo famoco = api.famoco();
        assertEquals("A101", famoco.salle);

        String[] day = Times.dayWindow(Times.parse("2026-10-05T06:00:00Z"), 0, TimeZone.getTimeZone("Indian/Reunion"));
        Models.RoomActivity atelier = null;
        for (Models.RoomActivity a : api.activities(day[0], day[1])) if (a.nom.startsWith("Atelier Python")) atelier = a;
        assertNotNull(atelier);

        final Models.SessionState session = api.startSession(atelier.id);
        assertEquals(2, session.counts.pending);

        final List<String> results = new ArrayList<String>();
        MockCardReader reader = new MockCardReader();
        reader.start(new CardReader.Listener() { // même chemin que RollCallActivity : carte -> scan
            @Override
            public void onCardDetected(String cardId) {
                try {
                    results.add(api.scan(session.id, cardId).status);
                } catch (ApiException e) {
                    results.add("erreur: " + e.getMessage());
                }
            }

            @Override
            public void onReaderStatus(String problem) {
            }
        });
        reader.simulate("DEMO-CARD-001");   // Alice, inscrite
        reader.simulate("DEMO-CARD-001");   // double scan
        reader.simulate("DEMO-CARD-003");   // Lina, non inscrite
        reader.simulate("CARTE-INCONNUE");
        assertEquals("[accepted, already_scanned, not_registered, unknown_card]", results.toString());

        Models.SessionState closed = api.close(session.id);
        assertFalse(closed.isOpen());
        assertEquals(1, closed.counts.present);
        assertEquals(1, closed.counts.absent);   // Noé n'a pas scanné -> absent
        assertEquals(0, closed.counts.pending);

        reader.simulate("DEMO-CARD-002");        // Noé arrive après la fin
        assertEquals("session_closed", results.get(4));
        assertEquals(1, api.close(session.id).counts.absent); // clôture rappelée : même résultat
    }

    /** Connexion automatique contre l'API réelle : sans activité imminente dans la salle, rien n'est ouvert. */
    @Test
    public void autoConnectAnswersWithoutSideEffect() throws Exception {
        Models.AutoConnect auto = api.autoConnect();
        assertTrue(auto.status.equals("none") || auto.status.equals("started") || auto.status.equals("joined")
                || auto.status.equals("already_in_session"));
        assertNotNull(auto.message);
        if (auto.status.equals("none")) assertNull(auto.session);
        else assertTrue(auto.hasSession());
    }
}
