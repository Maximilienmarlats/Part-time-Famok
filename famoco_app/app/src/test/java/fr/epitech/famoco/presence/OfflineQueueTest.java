package fr.epitech.famoco.presence;

import org.json.JSONObject;
import org.junit.Test;

import fr.epitech.famoco.presence.api.ApiException;
import fr.epitech.famoco.presence.api.JsonParser;
import fr.epitech.famoco.presence.api.Models;
import fr.epitech.famoco.presence.logic.OfflineQueue;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/** v3 : file des scans hors ligne, et lecture des champs retard / justification. */
public class OfflineQueueTest {
    @Test
    public void keepsFirstReadOfACardPerSession() {
        OfflineQueue q = new OfflineQueue();
        assertTrue(q.add(3, "04A1B2", 1000));
        assertFalse(q.add(3, "04A1B2", 2000));   // même carte, même appel : la première lecture fait foi
        assertTrue(q.add(4, "04A1B2", 3000));    // autre appel : gardée
        assertEquals(2, q.size());
        assertEquals(1, q.sizeFor(3));
        assertEquals(1000, q.snapshot().get(0).readAtMillis);
    }

    @Test
    public void rejectsUnusableIdsAndIsBounded() {
        OfflineQueue q = new OfflineQueue();
        assertFalse(q.add(3, "", 1));
        assertFalse(q.add(3, "AB\tCD", 1));
        assertFalse(q.add(0, "AB", 1));
        for (int i = 0; i < OfflineQueue.MAX; i++) assertTrue(q.add(1, "C" + i, i));
        assertFalse(q.add(1, "ONE-MORE", 1));
    }

    @Test
    public void survivesEncodeDecodeInOrder() {
        OfflineQueue q = new OfflineQueue();
        q.add(3, "DEMO-CARD-002", 1759640700000L);
        q.add(3, "DEMO-CARD-001", 1759640710000L);
        OfflineQueue back = OfflineQueue.decode(q.encode());
        assertEquals(2, back.size());
        assertEquals("DEMO-CARD-002", back.snapshot().get(0).cardId);
        assertEquals(1759640710000L, back.snapshot().get(1).readAtMillis);
        back.remove(back.snapshot().get(0));
        assertEquals("DEMO-CARD-001", back.snapshot().get(0).cardId);
    }

    @Test
    public void corruptedStorageNeverThrows() {
        assertEquals(0, OfflineQueue.decode(null).size());
        assertEquals(0, OfflineQueue.decode("n'importe quoi").size());
        assertEquals(1, OfflineQueue.decode("v1\nx\ty\tz\n3\t12\tOK\n\n").size());
    }

    @Test
    public void onlyTransientErrorsAreQueued() {
        assertTrue(OfflineQueue.shouldQueue(new ApiException(ApiException.Kind.NETWORK, 0, null)));
        assertTrue(OfflineQueue.shouldQueue(new ApiException(ApiException.Kind.TIMEOUT, 0, null)));
        assertTrue(OfflineQueue.shouldQueue(new ApiException(ApiException.Kind.HTTP, 503, null)));
        assertTrue(OfflineQueue.shouldQueue(new ApiException(ApiException.Kind.HTTP, 429, null)));
        assertFalse(OfflineQueue.shouldQueue(new ApiException(ApiException.Kind.HTTP, 401, null)));
        assertFalse(OfflineQueue.shouldQueue(new ApiException(ApiException.Kind.HTTP, 404, null)));
        assertFalse(OfflineQueue.shouldQueue(new ApiException(ApiException.Kind.INVALID_RESPONSE, 0, null)));
    }

    @Test
    public void parsesLateScanAndOlderServers() throws Exception {
        Models.ScanOutcome late = JsonParser.scan(new JSONObject("{\"status\":\"accepted\",\"message\":\"Présence enregistrée — en retard (23 min)\","
                + "\"card_id\":\"DEMO-CARD-002\",\"student\":{\"id\":2,\"nom\":\"Noé\"},\"scanned_at\":\"2026-10-05T05:23:00Z\","
                + "\"late_minutes\":23,\"offline\":false,"
                + "\"counts\":{\"registered\":2,\"present\":2,\"absent\":0,\"pending\":0,\"late\":1,\"justified\":0}}"));
        assertTrue(late.isLate());
        assertEquals(23, late.lateMinutes);
        assertEquals(1, late.counts.late);
        Models.ScanOutcome old = JsonParser.scan(new JSONObject("{\"status\":\"accepted\",\"message\":\"ok\",\"card_id\":\"X\","
                + "\"student\":null,\"scanned_at\":null,\"counts\":{\"registered\":1,\"present\":1,\"absent\":0,\"pending\":0}}"));
        assertFalse(old.isLate());
        assertEquals(0, old.counts.justified);
    }
}
