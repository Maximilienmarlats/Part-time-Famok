package fr.epitech.famoco.presence.api;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/**
 * JSON de famoco_api -> modèles. N'utilise que getString sur des chaînes et getInt sur des entiers
 * (comportement identique entre l'org.json d'Android et celui de json.org utilisé en test Gradle).
 */
public final class JsonParser {
    private JsonParser() {
    }

    public static Models.FamocoInfo famoco(JSONObject o) throws JSONException {
        return new Models.FamocoInfo(o.getInt("id"), o.getString("nom"), o.getInt("room_id"),
                o.getJSONObject("salle").getString("nom"));
    }

    public static List<Models.RoomActivity> activities(JSONArray array) throws JSONException {
        List<Models.RoomActivity> out = new ArrayList<Models.RoomActivity>();
        for (int i = 0; i < array.length(); i++) {
            JSONObject o = array.getJSONObject(i);
            int sessionId = 0;
            String sessionStatus = null;
            if (!o.isNull("session")) {
                JSONObject s = o.getJSONObject("session");
                sessionId = s.getInt("id");
                sessionStatus = s.getString("status");
            }
            out.add(new Models.RoomActivity(o.getInt("id"), o.getString("nom"), o.getString("starts_at"),
                    o.getString("ends_at"), o.getBoolean("suggested"), sessionId, sessionStatus,
                    o.optBoolean("badge_required", false), o.optBoolean("exit_scan", false)));
        }
        return out;
    }

    public static Models.Counts counts(JSONObject o) throws JSONException {
        // late / justified : ajoutés en v3, absents d'un serveur plus ancien -> 0.
        Models.Counts counts = new Models.Counts(o.getInt("registered"), o.getInt("present"), o.getInt("absent"),
                o.getInt("pending"), o.optInt("late", 0), o.optInt("justified", 0));
        counts.left = o.optInt("left", 0);
        counts.earlyLeave = o.optInt("early_leave", 0);
        return counts;
    }

    public static Models.SessionState session(JSONObject o) throws JSONException {
        JSONObject activity = o.getJSONObject("activity");
        JSONArray rows = o.getJSONArray("records");
        List<Models.StudentRecord> records = new ArrayList<Models.StudentRecord>();
        for (int i = 0; i < rows.length(); i++) {
            JSONObject r = rows.getJSONObject(i);
            Models.StudentRecord record = new Models.StudentRecord(r.getInt("student_id"), r.getString("nom"), r.getString("status"),
                    r.isNull("scanned_at") ? null : r.getString("scanned_at"), lateMinutes(r), r.optBoolean("justified", false));
            record.method = optText(r, "method");
            record.leftAt = optText(r, "left_at");
            records.add(record);
        }
        Models.SessionState state = new Models.SessionState(o.getInt("id"), o.getString("status"), activity.getInt("id"),
                activity.getString("nom"), activity.getString("starts_at"), activity.getString("ends_at"),
                o.getJSONObject("salle").getString("nom"), counts(o.getJSONObject("counts")), records);
        state.exitScan = o.optBoolean("exit_scan", false);
        state.badgeRequired = o.optBoolean("badge_required", false);
        return state;
    }

    public static Models.ExitOutcome exit(JSONObject o) throws JSONException {
        String student = o.isNull("student") ? null : o.getJSONObject("student").getString("nom");
        int early = o.has("early_leave_minutes") && !o.isNull("early_leave_minutes") ? o.getInt("early_leave_minutes") : 0;
        return new Models.ExitOutcome(o.getString("status"), o.getString("message"), student, early,
                counts(o.getJSONObject("counts")));
    }

    /** Chaîne facultative : absente ou null -> null. */
    private static String optText(JSONObject o, String key) throws JSONException {
        return o.has(key) && !o.isNull(key) ? o.getString(key) : null;
    }

    /** Premier identifiant de session d'une liste GET /attendance-sessions, 0 si vide. */
    public static int firstSessionId(JSONArray array) throws JSONException {
        return array.length() == 0 ? 0 : array.getJSONObject(0).getInt("id");
    }

    public static Models.ScanOutcome scan(JSONObject o) throws JSONException {
        String student = o.isNull("student") ? null : o.getJSONObject("student").getString("nom");
        return new Models.ScanOutcome(o.getString("status"), o.getString("message"), o.getString("card_id"),
                student, counts(o.getJSONObject("counts")), lateMinutes(o));
    }

    /** "late_minutes" : entier, null ou absent (serveur antérieur à la v3) -> 0. */
    private static int lateMinutes(JSONObject o) throws JSONException {
        return o.has("late_minutes") && !o.isNull("late_minutes") ? o.getInt("late_minutes") : 0;
    }

    public static Models.AutoConnect autoConnect(JSONObject o) throws JSONException {
        Models.SessionState session = o.isNull("session") ? null : session(o.getJSONObject("session"));
        String next = o.isNull("next_activity") ? null : o.getJSONObject("next_activity").getString("nom");
        String connectAt = o.isNull("connect_at") ? null : o.getString("connect_at");
        return new Models.AutoConnect(o.getString("status"), o.getString("message"), session, next, connectAt);
    }

    /** Champ "detail" d'une erreur FastAPI s'il s'agit d'un texte, sinon null. */
    public static String errorDetail(String body) {
        try {
            Object detail = new JSONObject(body).opt("detail");
            return detail instanceof String ? (String) detail : null;
        } catch (JSONException e) {
            return null;
        }
    }
}
