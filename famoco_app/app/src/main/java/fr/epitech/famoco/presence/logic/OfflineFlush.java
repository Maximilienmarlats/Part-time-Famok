package fr.epitech.famoco.presence.logic;

import java.util.List;

import fr.epitech.famoco.presence.api.ApiClient;
import fr.epitech.famoco.presence.api.ApiException;
import fr.epitech.famoco.presence.api.Models;

/**
 * Envoi de la file hors ligne (Java pur, testé sur JVM contre l'API réelle). Bloquant : thread réseau uniquement.
 * Chaque carte part avec son heure de lecture ; elle quitte la file dès que le serveur a répondu (acceptée ou
 * refusée), ou sur un refus définitif. Au premier problème réseau, l'envoi s'arrête : le reste attend le prochain essai.
 */
public final class OfflineFlush {
    /** Accès à la file persistée (OfflineStore sur l'appareil, mémoire dans les tests). */
    public interface Store {
        List<OfflineQueue.Entry> snapshot();

        void remove(OfflineQueue.Entry entry);
    }

    public static final class Result {
        public int sent;          // acceptées (ou déjà enregistrées) par le serveur
        public int refused;       // refusées : appel terminé depuis trop longtemps, carte inconnue, non inscrit…
        public boolean interrupted; // réseau toujours absent
        public Models.ScanOutcome lastForSession; // dernier résultat pour l'appel affiché (compteurs à jour)
    }

    private OfflineFlush() {
    }

    public static Result run(ApiClient api, Store store, int currentSessionId) {
        Result result = new Result();
        for (OfflineQueue.Entry entry : store.snapshot()) {
            try {
                Models.ScanOutcome outcome = api.scan(entry.sessionId, entry.cardId, Times.utcIso(entry.readAtMillis));
                store.remove(entry);
                ScanDisplay.Kind kind = ScanDisplay.of(outcome.status);
                if (kind == ScanDisplay.Kind.ACCEPTED || kind == ScanDisplay.Kind.ALREADY_SCANNED) result.sent++;
                else result.refused++;
                if (entry.sessionId == currentSessionId) result.lastForSession = outcome;
            } catch (ApiException error) {
                if (OfflineQueue.keepForRetry(error)) {
                    result.interrupted = true;
                    break;
                }
                store.remove(entry); // refus définitif (appel introuvable, requête invalide) : inutile de réessayer
                result.refused++;
            }
        }
        return result;
    }
}
