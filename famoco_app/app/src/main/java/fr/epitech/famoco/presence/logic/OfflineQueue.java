package fr.epitech.famoco.presence.logic;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

import fr.epitech.famoco.presence.api.ApiException;

/**
 * Cartes lues pendant une coupure réseau, en attente d'envoi au serveur avec leur heure de lecture.
 * Java pur (testé sur JVM) ; la persistance sur l'appareil est faite par {@code OfflineStore}.
 *
 * Règles :
 * - une même carte n'est gardée qu'une fois par appel (la première lecture fait foi, c'est la plus tôt) ;
 * - la file est bornée (MAX) : au-delà, le scan est refusé plutôt que de grossir sans limite ;
 * - l'ordre de lecture est conservé à l'envoi.
 */
public final class OfflineQueue {
    public static final int MAX = 500;
    private static final String HEADER = "v1";

    public static final class Entry {
        public final int sessionId;
        public final String cardId;
        public final long readAtMillis;

        public Entry(int sessionId, String cardId, long readAtMillis) {
            this.sessionId = sessionId;
            this.cardId = cardId;
            this.readAtMillis = readAtMillis;
        }

        boolean sameScan(Entry other) {
            return sessionId == other.sessionId && cardId.equals(other.cardId) && readAtMillis == other.readAtMillis;
        }
    }

    private final List<Entry> entries = new ArrayList<Entry>();

    /** Faut-il garder le scan pour plus tard ? Oui si le serveur n'a pas pu répondre ou est momentanément
     *  indisponible ; non pour un refus définitif (jeton invalide, appel introuvable, requête refusée). */
    public static boolean shouldQueue(ApiException error) {
        switch (error.kind) {
            case NETWORK:
            case TIMEOUT:
                return true;
            case HTTP:
                return error.status == 429 || error.status == 502 || error.status == 503 || error.status == 504;
            default:
                return false;
        }
    }

    /** À l'envoi de la file : faut-il garder la carte pour un prochain essai ? En plus des erreurs passagères, un
     *  jeton refusé (401/403) se corrige dans les réglages : on ne jette pas des présences pour autant. */
    public static boolean keepForRetry(ApiException error) {
        return shouldQueue(error) || (error.kind == ApiException.Kind.HTTP && (error.status == 401 || error.status == 403));
    }

    /** Ajoute une lecture. false si cette carte attend déjà pour cet appel, si l'identifiant est inutilisable
     *  ou si la file est pleine. */
    public boolean add(int sessionId, String cardId, long readAtMillis) {
        if (sessionId <= 0 || cardId == null || cardId.isEmpty() || hasControlChar(cardId)) return false;
        if (contains(sessionId, cardId) || entries.size() >= MAX) return false;
        entries.add(new Entry(sessionId, cardId, readAtMillis));
        return true;
    }

    public boolean contains(int sessionId, String cardId) {
        for (Entry e : entries) {
            if (e.sessionId == sessionId && e.cardId.equals(cardId)) return true;
        }
        return false;
    }

    /** Retire une lecture envoyée (ou définitivement refusée). */
    public void remove(Entry entry) {
        for (int i = 0; i < entries.size(); i++) {
            if (entries.get(i).sameScan(entry)) {
                entries.remove(i);
                return;
            }
        }
    }

    public List<Entry> snapshot() {
        return Collections.unmodifiableList(new ArrayList<Entry>(entries));
    }

    public int size() {
        return entries.size();
    }

    public int sizeFor(int sessionId) {
        int n = 0;
        for (Entry e : entries) {
            if (e.sessionId == sessionId) n++;
        }
        return n;
    }

    // ------------------------------------------------------------------ persistance (texte)

    /** Une ligne par lecture : session, heure (ms epoch), carte, séparés par une tabulation. */
    public String encode() {
        StringBuilder out = new StringBuilder(HEADER).append('\n');
        for (Entry e : entries) {
            out.append(e.sessionId).append('\t').append(e.readAtMillis).append('\t').append(e.cardId).append('\n');
        }
        return out.toString();
    }

    /** Lecture tolérante : une ligne abîmée est ignorée, jamais une exception (la file ne doit pas bloquer l'appli). */
    public static OfflineQueue decode(String text) {
        OfflineQueue queue = new OfflineQueue();
        if (text == null || !text.startsWith(HEADER + "\n")) return queue;
        for (String line : text.substring(HEADER.length() + 1).split("\n")) {
            String[] parts = line.split("\t", 3);
            if (parts.length != 3) continue;
            try {
                queue.add(Integer.parseInt(parts[0]), parts[2], Long.parseLong(parts[1]));
            } catch (NumberFormatException ignored) {
                // ligne ignorée
            }
        }
        return queue;
    }

    private static boolean hasControlChar(String value) {
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            if (c < 0x20 || c == 0x7f) return true;
        }
        return false;
    }
}
