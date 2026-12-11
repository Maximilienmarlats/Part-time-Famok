package fr.epitech.famoco.presence;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.Charset;

import fr.epitech.famoco.presence.api.ApiClient;
import fr.epitech.famoco.presence.api.ApiException;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

/** Pannes réseau et réponses anormales : jamais d'exception brute, toujours un message en français. */
public class ApiClientErrorsTest {
    private MiniServer server;
    private volatile int status;
    private volatile String body;
    private volatile long delayMs;
    private volatile String lastToken;
    private volatile String location;

    @Before
    public void startServer() throws IOException {
        server = new MiniServer(new MiniServer.Handler() {
            @Override
            public void handle(String token, OutputStream out) throws IOException {
                lastToken = token;
                try {
                    Thread.sleep(delayMs);
                } catch (InterruptedException ignored) {
                    Thread.currentThread().interrupt();
                }
                MiniServer.respond(out, status, location, body);
            }
        });
    }

    @After
    public void stopServer() throws IOException {
        server.stop();
    }

    private ApiClient client(String token) {
        return new ApiClient("http://127.0.0.1:" + server.port() + "/", 1, token, 1000, 500);
    }

    private ApiException failing(ApiClient api) {
        try {
            api.famoco();
            fail("exception attendue");
            return null;
        } catch (ApiException e) {
            assertFalse(e.getMessage().contains("Exception"));
            return e;
        }
    }

    @Test
    public void serviceUnavailable() {
        status = 503;
        body = "{\"detail\":\"API EPITECH injoignable\"}";
        ApiException e = failing(client(""));
        assertEquals(ApiException.Kind.HTTP, e.kind);
        assertTrue(e.getMessage().contains("EPITECH est indisponible"));
    }

    @Test
    public void unauthorizedTerminalAndTokenHeader() {
        status = 401;
        body = "{\"detail\":\"Terminal non autorisé\"}";
        assertTrue(failing(client("jeton")).getMessage().contains("jeton du terminal"));
        assertEquals("jeton", lastToken);
    }

    @Test
    public void businessErrorShowsServerDetail() {
        status = 404;
        body = "{\"detail\":\"Famoco introuvable\"}";
        assertEquals("Famoco introuvable", failing(client("")).getMessage());
        assertEquals(null, lastToken); // pas d'en-tête si aucun jeton configuré
    }

    @Test
    public void invalidJson() {
        status = 200;
        body = "<html>proxy</html>";
        assertEquals(ApiException.Kind.INVALID_RESPONSE, failing(client("")).kind);
    }

    @Test
    public void missingField() {
        status = 200;
        body = "{\"id\":1}";
        assertEquals(ApiException.Kind.INVALID_RESPONSE, failing(client("")).kind);
    }

    @Test
    public void timeout() {
        status = 200;
        body = "{}";
        delayMs = 1500;
        ApiException e = failing(client(""));
        assertEquals(ApiException.Kind.TIMEOUT, e.kind);
        assertTrue(e.getMessage().contains("délai dépassé"));
    }

    @Test
    public void serverUnreachable() throws IOException {
        ServerSocket socket = new ServerSocket(0);
        int port = socket.getLocalPort();
        socket.close(); // port libre : personne n'écoute
        ApiException e = failing(new ApiClient("http://127.0.0.1:" + port, 1, "", 1000, 1000));
        assertEquals(ApiException.Kind.NETWORK, e.kind);
        assertTrue(e.getMessage().startsWith("Impossible de contacter le serveur."));
    }

    @Test
    public void redirectIsRefusedAndTokenNeverLeavesTheServer() throws IOException {
        final String[] leaked = {null};
        MiniServer elsewhere = new MiniServer(new MiniServer.Handler() {
            @Override
            public void handle(String token, OutputStream out) throws IOException {
                leaked[0] = token;
                MiniServer.respond(out, 200, null, "");
            }
        });
        try {
            status = 302;
            body = "";
            location = "http://127.0.0.1:" + elsewhere.port() + "/famocos/1";
            ApiException e = failing(client("jeton"));
            assertEquals(ApiException.Kind.HTTP, e.kind);
            assertEquals(302, e.status);
            assertTrue(e.getMessage().contains("redirige"));
            assertEquals("jeton", lastToken);   // envoyé au serveur configuré…
            assertEquals(null, leaked[0]);      // …jamais à l'adresse de redirection
        } finally {
            elsewhere.stop();
        }
    }

    @Test
    public void malformedUrlInSettings() {
        assertEquals(ApiException.Kind.NETWORK, failing(new ApiClient("pas une url", 1, "")).kind);
    }

    /**
     * Serveur HTTP minimal sur java.net : com.sun.net.httpserver n'est pas dans android.jar,
     * donc introuvable quand Gradle compile les tests unitaires.
     */
    private static final class MiniServer {
        interface Handler {
            void handle(String deviceToken, OutputStream out) throws IOException;
        }

        private final ServerSocket socket;

        MiniServer(final Handler handler) throws IOException {
            socket = new ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"));
            Thread thread = new Thread(new Runnable() {
                @Override
                public void run() {
                    while (!socket.isClosed()) {
                        try (Socket client = socket.accept()) {
                            handler.handle(readDeviceToken(client.getInputStream()), client.getOutputStream());
                        } catch (IOException ignored) {
                            // client parti (délai dépassé) ou serveur arrêté
                        }
                    }
                }
            });
            thread.setDaemon(true);
            thread.start();
        }

        int port() {
            return socket.getLocalPort();
        }

        void stop() throws IOException {
            socket.close();
        }

        /** Lit les en-têtes de la requête (GET, sans corps) et renvoie X-Device-Token, ou null. */
        private static String readDeviceToken(InputStream in) throws IOException {
            String token = null;
            StringBuilder line = new StringBuilder();
            int c;
            while ((c = in.read()) != -1) {
                if (c == '\r') continue;
                if (c != '\n') {
                    line.append((char) c);
                    continue;
                }
                if (line.length() == 0) break; // fin des en-têtes
                int colon = line.indexOf(":");
                if (colon > 0 && line.substring(0, colon).trim().equalsIgnoreCase("X-Device-Token")) {
                    token = line.substring(colon + 1).trim();
                }
                line.setLength(0);
            }
            return token;
        }

        static void respond(OutputStream out, int status, String location, String body) throws IOException {
            byte[] bytes = body.getBytes(Charset.forName("UTF-8"));
            String head = "HTTP/1.1 " + status + " Test\r\n"
                    + (location != null ? "Location: " + location + "\r\n" : "")
                    + "Content-Type: application/json\r\n"
                    + "Content-Length: " + bytes.length + "\r\n"
                    + "Connection: close\r\n\r\n";
            out.write(head.getBytes(Charset.forName("ISO-8859-1")));
            out.write(bytes);
            out.flush();
        }
    }
}
