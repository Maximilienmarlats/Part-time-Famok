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

/** v4 : badge encadrant, sortie, présence sans carte — et compatibilité avec un serveur plus ancien. */
public class V4ParserTest {
    @Test
    public void activityFlags() throws Exception {
        List<Models.RoomActivity> list = JsonParser.activities(new JSONArray("["
                + "{\"id\":1,\"nom\":\"A\",\"starts_at\":\"2026-10-05T05:00:00Z\",\"ends_at\":\"2026-10-05T07:00:00Z\",\"suggested\":true,"
                + "\"session\":null,\"badge_required\":true,\"exit_scan\":true},"
                + "{\"id\":2,\"nom\":\"B\",\"starts_at\":\"2026-10-05T07:00:00Z\",\"ends_at\":\"2026-10-05T08:00:00Z\",\"suggested\":false,"
                + "\"session\":{\"id\":4,\"status\":\"open\"},\"badge_required\":true}]"));
        assertTrue(list.get(0).needsBadgeToStart());
        assertTrue(list.get(0).exitScan);
        assertFalse(list.get(1).needsBadgeToStart()); // appel déjà ouvert : on le rejoint sans badge
    }

    @Test
    public void sessionWithExitAndManual() throws Exception {
        Models.SessionState s = JsonParser.session(new JSONObject("{\"id\":3,\"status\":\"open\","
                + "\"activity\":{\"id\":1,\"nom\":\"A\",\"starts_at\":\"2026-10-05T05:00:00Z\",\"ends_at\":\"2026-10-05T07:00:00Z\"},"
                + "\"counts\":{\"registered\":2,\"present\":2,\"absent\":0,\"pending\":0,\"left\":1,\"early_leave\":1},"
                + "\"salle\":{\"id\":1,\"nom\":\"A101\"},\"exit_scan\":true,\"badge_required\":true,"
                + "\"records\":[{\"student_id\":1,\"nom\":\"Alice\",\"status\":\"present\",\"scanned_at\":\"2026-10-05T05:02:00Z\","
                + "\"method\":\"manual\",\"left_at\":\"2026-10-05T06:30:00Z\"},"
                + "{\"student_id\":2,\"nom\":\"Noé\",\"status\":\"pending\",\"scanned_at\":null,\"method\":null,\"left_at\":null}]}"));
        assertTrue(s.exitScan);
        assertTrue(s.badgeRequired);
        assertEquals(1, s.counts.earlyLeave);
        assertEquals("manual", s.records.get(0).method);
        assertEquals("2026-10-05T06:30:00Z", s.records.get(0).leftAt);
        assertTrue(s.records.get(1).isPending());
        assertNull(s.records.get(1).leftAt);
    }

    @Test
    public void exitOutcomeAndBadgeRequiredAutoConnect() throws Exception {
        Models.ExitOutcome e = JsonParser.exit(new JSONObject("{\"status\":\"left\",\"message\":\"Départ anticipé : 30 min avant la fin\","
                + "\"card_id\":\"X\",\"student\":{\"id\":1,\"nom\":\"Alice\"},\"left_at\":\"2026-10-05T06:30:00Z\","
                + "\"early_leave_minutes\":30,\"counts\":{\"registered\":2,\"present\":1,\"absent\":0,\"pending\":1}}"));
        assertTrue(e.isRecorded());
        assertEquals(30, e.earlyLeaveMinutes);
        Models.AutoConnect a = JsonParser.autoConnect(new JSONObject("{\"status\":\"badge_required\",\"message\":\"Badgez\","
                + "\"session\":null,\"next_activity\":{\"id\":1,\"nom\":\"A\",\"starts_at\":\"2026-10-05T05:00:00Z\","
                + "\"ends_at\":\"2026-10-05T07:00:00Z\"},\"connect_at\":null}"));
        assertTrue(a.needsBadge());
        assertFalse(a.hasSession());
    }

    @Test
    public void foldIgnoresAccentsAndCase() {
        assertEquals("noe fictif", fr.epitech.famoco.presence.logic.TextSearch.fold("  Noé FICTIF "));
    }
}
