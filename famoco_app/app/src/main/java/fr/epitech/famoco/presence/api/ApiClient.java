package fr.epitech.famoco.presence.api;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.SocketTimeoutException;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.Charset;
import java.util.List;

/**
 * Client HTTP de famoco_api. Le terminal ne parle qu'à ce service, jamais à EPITECH.
 * Méthodes bloquantes : à appeler hors du thread UI. Aucune dépendance Android (testé sur JVM).
 */
public final class ApiClient {
    private static final int CONNECT_TIMEOUT_MS = 5000;
    private static final int READ_TIMEOUT_MS = 10000;
    private static final Charset UTF8 = Charset.forName("UTF-8");

    private final String baseUrl;
    private final int famocoId;
    private final String deviceToken;
    private final int connectTimeoutMs;
    private final int readTimeoutMs;

    public ApiClient(String baseUrl, int famocoId, String deviceToken) {
        this(baseUrl, famocoId, deviceToken, CONNECT_TIMEOUT_MS, READ_TIMEOUT_MS);
    }

    /** Délais réglables (tests). */
    public ApiClient(String baseUrl, int famocoId, String deviceToken, int connectTimeoutMs, int readTimeoutMs) {
        this.connectTimeoutMs = connectTimeoutMs;
        this.readTimeoutMs = readTimeoutMs;
        String url = baseUrl == null ? "" : baseUrl.trim();
        while (url.endsWith("/")) url = url.substring(0, url.length() - 1);
        this.baseUrl = url;
        this.famocoId = famocoId;
        this.deviceToken = deviceToken == null ? "" : deviceToken.trim();
    }

    public Models.FamocoInfo famoco() throws ApiException {
        return parse(new Parser<Models.FamocoInfo>() {
            @Override
            public Models.FamocoInfo parse(String body) throws JSONException {
                return JsonParser.famoco(new JSONObject(body));
            }
        }, request("GET", "/famocos/" + famocoId, null));
    }

    /** from / to : instants ISO UTC ("2026-10-05T00:00:00Z"). */
    public List<Models.RoomActivity> activities(String from, String to) throws ApiException {
        String query = "?from=" + encode(from) + "&to=" + encode(to);
        return parse(new Parser<List<Models.RoomActivity>>() {
            @Override
            public List<Models.RoomActivity> parse(String body) throws JSONException {
                return JsonParser.activities(new JSONArray(body));
            }
        }, request("GET", "/famocos/" + famocoId + "/activities" + query, null));
    }

    /** Appel encore ouvert lancé par ce terminal (reprise après redémarrage), null s'il n'y en a pas. */
    public Models.SessionState openSessionOfThisTerminal() throws ApiException {
        int id = parse(new Parser<Integer>() {
            @Override
            public Integer parse(String body) throws JSONException {
                return JsonParser.firstSessionId(new JSONArray(body));
            }
        }, request("GET", "/attendance-sessions?status=open&famoco_id=" + famocoId, null));
        return id == 0 ? null : session(id);
    }

    /**
     * Connexion automatique : si le terminal n'est pas déjà en activité, le serveur le connecte à l'activité de sa
     * salle qui commence dans moins de 15 minutes (ou qui a commencé). Sans effet sinon ; peut être rappelée.
     */
    public Models.AutoConnect autoConnect() throws ApiException {
        return parse(new Parser<Models.AutoConnect>() {
            @Override
            public Models.AutoConnect parse(String body) throws JSONException {
                return JsonParser.autoConnect(new JSONObject(body));
            }
        }, request("POST", "/famocos/" + famocoId + "/auto-connect", new JSONObject()));
    }

    public Models.SessionState startSession(int activityId) throws ApiException {
        return startSession(activityId, null);
    }

    /** supervisorCard : badge encadrant lu sur le terminal (exigé pour OUVRIR un appel si le serveur le demande). */
    public Models.SessionState startSession(int activityId, String supervisorCard) throws ApiException {
        try {
            JSONObject body = new JSONObject().put("famoco_id", famocoId).put("activity_id", activityId);
            if (supervisorCard != null) body.put("supervisor_card", supervisorCard);
            return parseSession(request("POST", "/attendance-sessions", body));
        } catch (JSONException e) {
            throw new ApiException(ApiException.Kind.INVALID_RESPONSE, 0, null);
        }
    }

    public Models.SessionState session(int sessionId) throws ApiException {
        return parseSession(request("GET", "/attendance-sessions/" + sessionId, null));
    }

    public Models.ScanOutcome scan(int sessionId, String cardId) throws ApiException {
        return scan(sessionId, cardId, null);
    }

    /**
     * readAtUtc : heure de lecture ISO UTC pour un scan lu hors ligne et envoyé plus tard ; null pour un scan en direct
     * (le serveur prend alors sa propre heure).
     */
    public Models.ScanOutcome scan(int sessionId, String cardId, String readAtUtc) throws ApiException {
        try {
            JSONObject body = new JSONObject().put("card_id", cardId);
            if (readAtUtc != null) body.put("scanned_at", readAtUtc);
            return parse(new Parser<Models.ScanOutcome>() {
                @Override
                public Models.ScanOutcome parse(String text) throws JSONException {
                    return JsonParser.scan(new JSONObject(text));
                }
            }, request("POST", "/attendance-sessions/" + sessionId + "/scan", body));
        } catch (JSONException e) {
            throw new ApiException(ApiException.Kind.INVALID_RESPONSE, 0, null);
        }
    }

    /** Clôture idempotente : peut être rappelée sans risque si la première réponse a été perdue. */
    public Models.SessionState close(int sessionId) throws ApiException {
        return close(sessionId, null);
    }

    public Models.SessionState close(int sessionId, String supervisorCard) throws ApiException {
        try {
            JSONObject body = new JSONObject();
            if (supervisorCard != null) body.put("supervisor_card", supervisorCard);
            return parseSession(request("POST", "/attendance-sessions/" + sessionId + "/close", body));
        } catch (JSONException e) {
            throw new ApiException(ApiException.Kind.INVALID_RESPONSE, 0, null);
        }
    }

    /** Carte oubliée : présence validée par un encadrant pour un étudiant de la liste (v4). */
    public Models.ScanOutcome manualPresence(int sessionId, int studentId, String supervisorCard) throws ApiException {
        try {
            JSONObject body = new JSONObject().put("student_id", studentId);
            if (supervisorCard != null) body.put("supervisor_card", supervisorCard);
            return parse(new Parser<Models.ScanOutcome>() {
                @Override
                public Models.ScanOutcome parse(String text) throws JSONException {
                    return JsonParser.scan(new JSONObject(text));
                }
            }, request("POST", "/attendance-sessions/" + sessionId + "/manual", body));
        } catch (JSONException e) {
            throw new ApiException(ApiException.Kind.INVALID_RESPONSE, 0, null);
        }
    }

    /** Pointage de sortie (2ᵉ scan), si l'activité l'a activé (v4). */
    public Models.ExitOutcome exitScan(int sessionId, String cardId) throws ApiException {
        try {
            JSONObject body = new JSONObject().put("card_id", cardId);
            return parse(new Parser<Models.ExitOutcome>() {
                @Override
                public Models.ExitOutcome parse(String text) throws JSONException {
                    return JsonParser.exit(new JSONObject(text));
                }
            }, request("POST", "/attendance-sessions/" + sessionId + "/exit-scan", body));
        } catch (JSONException e) {
            throw new ApiException(ApiException.Kind.INVALID_RESPONSE, 0, null);
        }
    }

    /** État du terminal pour la santé du parc (v4). batteryPercent < 0 : inconnu. */
    public void heartbeat(int batteryPercent, boolean charging, boolean nfcEnabled, String appVersion) throws ApiException {
        try {
            JSONObject body = new JSONObject().put("charging", charging).put("nfc_enabled", nfcEnabled);
            if (batteryPercent >= 0) body.put("battery_percent", Math.min(100, batteryPercent));
            if (appVersion != null && !appVersion.isEmpty()) body.put("app_version", appVersion);
            request("POST", "/famocos/" + famocoId + "/heartbeat", body);
        } catch (JSONException e) {
            throw new ApiException(ApiException.Kind.INVALID_RESPONSE, 0, null);
        }
    }

    // ------------------------------------------------------------------ interne

    private interface Parser<T> {
        T parse(String body) throws JSONException;
    }

    private Models.SessionState parseSession(String body) throws ApiException {
        return parse(new Parser<Models.SessionState>() {
            @Override
            public Models.SessionState parse(String text) throws JSONException {
                return JsonParser.session(new JSONObject(text));
            }
        }, body);
    }

    private static <T> T parse(Parser<T> parser, String body) throws ApiException {
        try {
            return parser.parse(body);
        } catch (JSONException | RuntimeException e) {
            throw new ApiException(ApiException.Kind.INVALID_RESPONSE, 0, null);
        }
    }

    private String request(String method, String path, JSONObject body) throws ApiException {
        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL(baseUrl + path).openConnection();
            conn.setRequestMethod(method);
            conn.setConnectTimeout(connectTimeoutMs);
            conn.setReadTimeout(readTimeoutMs);
            conn.setUseCaches(false);
            // Jamais de redirection suivie : HttpURLConnection renverrait X-Device-Token à l'autre hôte (un portail
            // captif Wi-Fi, une adresse mal saisie…). famoco_api ne redirige aucune route d'API.
            conn.setInstanceFollowRedirects(false);
            conn.setRequestProperty("Accept", "application/json");
            if (!deviceToken.isEmpty()) conn.setRequestProperty("X-Device-Token", deviceToken);
            if (body != null) {
                byte[] bytes = body.toString().getBytes(UTF8);
                conn.setDoOutput(true);
                conn.setRequestProperty("Content-Type", "application/json; charset=utf-8");
                conn.setFixedLengthStreamingMode(bytes.length);
                OutputStream out = conn.getOutputStream();
                try {
                    out.write(bytes);
                } finally {
                    out.close();
                }
            }
            int status = conn.getResponseCode();
            if (status >= 300 && status < 400) throw new ApiException(ApiException.Kind.HTTP, status, null);
            String text = read(status >= 400 ? conn.getErrorStream() : conn.getInputStream());
            if (status >= 400) throw new ApiException(ApiException.Kind.HTTP, status, JsonParser.errorDetail(text));
            return text;
        } catch (SocketTimeoutException e) {
            throw new ApiException(ApiException.Kind.TIMEOUT, 0, null);
        } catch (IOException e) {
            throw new ApiException(ApiException.Kind.NETWORK, 0, null);
        } catch (IllegalArgumentException e) { // URL mal formée dans les réglages
            throw new ApiException(ApiException.Kind.NETWORK, 0, null);
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    private static String read(InputStream in) throws IOException {
        if (in == null) return "";
        try {
            ByteArrayOutputStream buffer = new ByteArrayOutputStream();
            byte[] chunk = new byte[4096];
            int n;
            while ((n = in.read(chunk)) != -1) buffer.write(chunk, 0, n);
            return new String(buffer.toByteArray(), UTF8);
        } finally {
            in.close();
        }
    }

    private static String encode(String value) {
        try {
            return URLEncoder.encode(value, "UTF-8");
        } catch (java.io.UnsupportedEncodingException e) {
            throw new IllegalStateException(e); // UTF-8 est toujours disponible
        }
    }
}
