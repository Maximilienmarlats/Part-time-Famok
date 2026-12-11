package fr.epitech.famoco.presence;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpHandler;
import com.sun.net.httpserver.HttpServer;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;

import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.nio.charset.Charset;

import fr.epitech.famoco.presence.api.ApiClient;
import fr.epitech.famoco.presence.api.ApiException;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

/** Pannes réseau et réponses anormales : jamais d'exception brute, toujours un message en français. */
public class ApiClientErrorsTest {
    private HttpServer server;
    private volatile int status;
    private volatile String body;
    private volatile long delayMs;
    private volatile String lastToken;
    private volatile String location;

    @Before
    public void startServer() throws IOException {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/", new HttpHandler() {
            @Override
            public void handle(HttpExchange exchange) throws IOException {
                lastToken = exchange.getRequestHeaders().getFirst("X-Device-Token");
                try {
                    Thread.sleep(delayMs);
                } catch (InterruptedException ignored) {
                    Thread.currentThread().interrupt();
                }
                byte[] bytes = body.getBytes(Charset.forName("UTF-8"));
                if (location != null) exchange.getResponseHeaders().set("Location", location);
                exchange.sendResponseHeaders(status, bytes.length);
                OutputStream out = exchange.getResponseBody();
                out.write(bytes);
                out.close();
            }
        });
        server.start();
    }

    @After
    public void stopServer() {
        server.stop(0);
    }

    private ApiClient client(String token) {
        return new ApiClient("http://127.0.0.1:" + server.getAddress().getPort() + "/", 1, token, 1000, 500);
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
        HttpServer elsewhere = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        elsewhere.createContext("/", new HttpHandler() {
            @Override
            public void handle(HttpExchange exchange) throws IOException {
                leaked[0] = exchange.getRequestHeaders().getFirst("X-Device-Token");
                exchange.sendResponseHeaders(200, -1);
                exchange.close();
            }
        });
        elsewhere.start();
        try {
            status = 302;
            body = "";
            location = "http://127.0.0.1:" + elsewhere.getAddress().getPort() + "/famocos/1";
            ApiException e = failing(client("jeton"));
            assertEquals(ApiException.Kind.HTTP, e.kind);
            assertEquals(302, e.status);
            assertTrue(e.getMessage().contains("redirige"));
            assertEquals("jeton", lastToken);   // envoyé au serveur configuré…
            assertEquals(null, leaked[0]);      // …jamais à l'adresse de redirection
        } finally {
            elsewhere.stop(0);
        }
    }

    @Test
    public void malformedUrlInSettings() {
        assertEquals(ApiException.Kind.NETWORK, failing(new ApiClient("pas une url", 1, "")).kind);
    }
}
