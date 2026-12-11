package fr.epitech.famoco.presence;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;

import java.util.List;

import fr.epitech.famoco.presence.api.JsonParser;
import fr.epitech.famoco.presence.api.Models;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/** Réponses au format exact de famoco_api (copiées depuis le serveur). */
public class JsonParserTest {
    @Test
    public void famoco() throws Exception {
        Models.FamocoInfo f = JsonParser.famoco(new JSONObject(
                "{\"nom\":\"Famoco 01\",\"room_id\":1,\"id\":1,\"salle\":{\"id\":1,\"nom\":\"A101\"}}"));
        assertEquals(1, f.id);
        assertEquals("A101", f.salle);
    }

    @Test
    public void activitiesWithAndWithoutSession() throws Exception {
        List<Models.RoomActivity> list = JsonParser.activities(new JSONArray("["
                + "{\"id\":1,\"nom\":\"Atelier\",\"starts_at\":\"2026-10-05T05:00:00Z\",\"ends_at\":\"2026-10-05T07:00:00Z\",\"suggested\":true,\"session\":null},"
                + "{\"id\":2,\"nom\":\"Web\",\"starts_at\":\"2026-10-05T07:00:00Z\",\"ends_at\":\"2026-10-05T08:00:00Z\",\"suggested\":false,\"session\":{\"id\":9,\"status\":\"closed\"}}]"));
        assertTrue(list.get(0).suggested);
        assertEquals(0, list.get(0).sessionId);
        assertTrue(list.get(1).isCallClosed());
        assertEquals(9, list.get(1).sessionId);
    }

    @Test
    public void sessionDetail() throws Exception {
        Models.SessionState s = JsonParser.session(new JSONObject("{\"id\":3,\"status\":\"open\",\"room_id\":1,\"famoco_id\":1,"
                + "\"started_at\":\"2026-10-05T05:01:00Z\",\"ended_at\":null,"
                + "\"activity\":{\"id\":1,\"nom\":\"Atelier\",\"starts_at\":\"2026-10-05T05:00:00Z\",\"ends_at\":\"2026-10-05T07:00:00Z\"},"
                + "\"counts\":{\"registered\":2,\"present\":1,\"absent\":0,\"pending\":1},\"salle\":{\"id\":1,\"nom\":\"A101\"},"
                + "\"records\":[{\"student_id\":1,\"nom\":\"Alice\",\"status\":\"present\",\"scanned_at\":\"2026-10-05T05:02:00Z\"},"
                + "{\"student_id\":2,\"nom\":\"Noé\",\"status\":\"pending\",\"scanned_at\":null}]}"));
        assertTrue(s.isOpen());
        assertEquals("A101", s.salle);
        assertEquals(1, s.counts.pending);
        assertTrue(s.records.get(0).isPresent());
        assertNull(s.records.get(1).scannedAt);
    }

    @Test
    public void scanOutcomes() throws Exception {
        String counts = "\"counts\":{\"registered\":2,\"present\":1,\"absent\":0,\"pending\":1}";
        Models.ScanOutcome ok = JsonParser.scan(new JSONObject("{\"status\":\"accepted\",\"message\":\"Présence enregistrée\","
                + "\"card_id\":\"C1\",\"student\":{\"id\":1,\"nom\":\"Alice\"},\"scanned_at\":\"2026-10-05T05:02:00Z\"," + counts + "}"));
        assertEquals("Alice", ok.studentNom);
        Models.ScanOutcome unknown = JsonParser.scan(new JSONObject("{\"status\":\"unknown_card\",\"message\":\"x\","
                + "\"card_id\":\"C9\",\"student\":null,\"scanned_at\":null," + counts + "}"));
        assertNull(unknown.studentNom);
        assertEquals(1, unknown.counts.present);
    }

    @Test
    public void errorDetailOnlyWhenText() {
        assertEquals("Famoco introuvable", JsonParser.errorDetail("{\"detail\":\"Famoco introuvable\"}"));
        assertNull(JsonParser.errorDetail("{\"detail\":[{\"loc\":[\"body\"],\"msg\":\"x\"}]}"));
        assertNull(JsonParser.errorDetail("<html>502</html>"));
        assertFalse(JsonParser.errorDetail("{\"detail\":\"a\"}").isEmpty());
    }

    @Test
    public void autoConnectStarted() throws Exception {
        Models.AutoConnect a = JsonParser.autoConnect(new JSONObject("{\"status\":\"started\","
                + "\"message\":\"Connecté automatiquement à « Atelier »\",\"next_activity\":null,\"connect_at\":null,"
                + "\"session\":{\"id\":3,\"status\":\"open\",\"room_id\":1,\"famoco_id\":1,"
                + "\"started_at\":\"2026-10-05T04:45:00Z\",\"ended_at\":null,"
                + "\"activity\":{\"id\":1,\"nom\":\"Atelier\",\"starts_at\":\"2026-10-05T05:00:00Z\",\"ends_at\":\"2026-10-05T07:00:00Z\"},"
                + "\"salle\":{\"id\":1,\"nom\":\"A101\"},\"counts\":{\"registered\":0,\"present\":0,\"absent\":0,\"pending\":0},"
                + "\"records\":[]}}"));
        assertTrue(a.hasSession());
        assertEquals(3, a.session.id);
        assertEquals("Connecté automatiquement à « Atelier »", a.message);
        assertNull(a.connectAt);
    }

    @Test
    public void autoConnectNothingYet() throws Exception {
        Models.AutoConnect a = JsonParser.autoConnect(new JSONObject("{\"status\":\"none\","
                + "\"message\":\"Prochaine activité : « Web »\",\"session\":null,"
                + "\"next_activity\":{\"id\":2,\"nom\":\"Web\",\"starts_at\":\"2026-10-05T07:00:00Z\",\"ends_at\":\"2026-10-05T08:00:00Z\"},"
                + "\"connect_at\":\"2026-10-05T06:45:00Z\"}"));
        assertFalse(a.hasSession());
        assertEquals("Web", a.nextActivityNom);
        assertEquals("2026-10-05T06:45:00Z", a.connectAt);
    }

    @Test
    public void autoConnectNoActivityAtAll() throws Exception {
        Models.AutoConnect a = JsonParser.autoConnect(new JSONObject("{\"status\":\"none\",\"message\":\"Aucune activité à venir dans cette salle\","
                + "\"session\":null,\"next_activity\":null,\"connect_at\":null}"));
        assertFalse(a.hasSession());
        assertNull(a.nextActivityNom);
    }
}
