package fr.epitech.famoco.presence.api;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/** Données renvoyées par famoco_api. Classes Java pures, sans dépendance Android. */
public final class Models {
    private Models() {
    }

    public static final class FamocoInfo {
        public final int id;
        public final String nom;
        public final int roomId;
        public final String salle;

        public FamocoInfo(int id, String nom, int roomId, String salle) {
            this.id = id;
            this.nom = nom;
            this.roomId = roomId;
            this.salle = salle;
        }
    }

    public static final class RoomActivity {
        public final int id;
        public final String nom;
        public final String startsAt;
        public final String endsAt;
        public final boolean suggested;
        public final int sessionId;        // 0 si aucun appel
        public final String sessionStatus; // null, "open" ou "closed"
        public final boolean badgeRequired; // ouvrir l'appel exige un badge encadrant
        public final boolean exitScan;      // pointage de sortie activé

        public RoomActivity(int id, String nom, String startsAt, String endsAt, boolean suggested, int sessionId, String sessionStatus) {
            this(id, nom, startsAt, endsAt, suggested, sessionId, sessionStatus, false, false);
        }

        public RoomActivity(int id, String nom, String startsAt, String endsAt, boolean suggested, int sessionId, String sessionStatus,
                            boolean badgeRequired, boolean exitScan) {
            this.id = id;
            this.nom = nom;
            this.startsAt = startsAt;
            this.endsAt = endsAt;
            this.suggested = suggested;
            this.sessionId = sessionId;
            this.sessionStatus = sessionStatus;
            this.badgeRequired = badgeRequired;
            this.exitScan = exitScan;
        }

        /** Il faut un badge encadrant pour commencer : appel pas encore ouvert et badge exigé. */
        public boolean needsBadgeToStart() {
            return badgeRequired && !isCallOpen();
        }

        public boolean isCallClosed() {
            return "closed".equals(sessionStatus);
        }

        public boolean isCallOpen() {
            return "open".equals(sessionStatus);
        }
    }

    public static final class Counts {
        public final int registered;
        public final int present;
        public final int absent;
        public final int pending;
        public final int late;       // présents arrivés en retard (inclus dans present)
        public final int justified;  // absences justifiées (incluses dans absent)
        public int left;             // sorties pointées (v4)
        public int earlyLeave;       // départs anticipés (v4)

        public Counts(int registered, int present, int absent, int pending) {
            this(registered, present, absent, pending, 0, 0);
        }

        public Counts(int registered, int present, int absent, int pending, int late, int justified) {
            this.registered = registered;
            this.present = present;
            this.absent = absent;
            this.pending = pending;
            this.late = late;
            this.justified = justified;
        }
    }

    public static final class StudentRecord {
        public final int studentId;
        public final String nom;
        public final String status;    // pending, present, absent
        public final String scannedAt; // null si non scanné
        public final int lateMinutes;  // 0 si à l'heure
        public final boolean justified;
        public String method;          // "card", "manual" ou null (v4)
        public String leftAt;          // pointage de sortie, ou null (v4)

        public StudentRecord(int studentId, String nom, String status, String scannedAt) {
            this(studentId, nom, status, scannedAt, 0, false);
        }

        public StudentRecord(int studentId, String nom, String status, String scannedAt, int lateMinutes, boolean justified) {
            this.studentId = studentId;
            this.nom = nom;
            this.status = status;
            this.scannedAt = scannedAt;
            this.lateMinutes = lateMinutes;
            this.justified = justified;
        }

        public boolean isPresent() {
            return "present".equals(status);
        }

        public boolean isPending() {
            return "pending".equals(status);
        }
    }

    public static final class SessionState {
        public final int id;
        public final String status; // open, closed
        public final int activityId;
        public final String activityNom;
        public final String startsAt;
        public final String endsAt;
        public final String salle;
        public final Counts counts;
        public final List<StudentRecord> records;
        public boolean exitScan;       // pointage de sortie activé pour l'activité (v4)
        public boolean badgeRequired;  // badge encadrant exigé pour terminer / valider sans carte (v4)

        public SessionState(int id, String status, int activityId, String activityNom, String startsAt, String endsAt,
                            String salle, Counts counts, List<StudentRecord> records) {
            this.id = id;
            this.status = status;
            this.activityId = activityId;
            this.activityNom = activityNom;
            this.startsAt = startsAt;
            this.endsAt = endsAt;
            this.salle = salle;
            this.counts = counts;
            this.records = Collections.unmodifiableList(new ArrayList<StudentRecord>(records));
        }

        public boolean isOpen() {
            return "open".equals(status);
        }
    }

    /** Résultat de POST /famocos/{id}/auto-connect. */
    public static final class AutoConnect {
        public final String status;           // started, joined, already_in_session, badge_required, qr_required, none
        public final String message;          // prêt à afficher
        public final SessionState session;    // null si status = none
        public final String nextActivityNom;  // null si aucune activité à venir
        public final String connectAt;        // ISO UTC : connexion automatique prévue à cette heure, ou null

        public AutoConnect(String status, String message, SessionState session, String nextActivityNom, String connectAt) {
            this.status = status;
            this.message = message;
            this.session = session;
            this.nextActivityNom = nextActivityNom;
            this.connectAt = connectAt;
        }

        /** Un appel à afficher : on bascule sur l'écran d'appel. */
        public boolean hasSession() {
            return session != null && session.isOpen();
        }

        /** L'activité de la salle commence : un encadrant doit badger pour ouvrir l'appel. */
        public boolean needsBadge() {
            return "badge_required".equals(status);
        }

        /** v6 : l'appel s'ouvre quand le responsable a scanné le QR-code reçu par e-mail ; le terminal attend. */
        public boolean waitsForQrCode() {
            return "qr_required".equals(status);
        }
    }

    public static final class ScanOutcome {
        public final String status;     // accepted, already_scanned, unknown_card, not_registered, session_closed
        public final String message;
        public final String cardId;
        public final String studentNom; // null si carte inconnue
        public final Counts counts;
        public final int lateMinutes;   // 0 si à l'heure (ou sans objet)

        public ScanOutcome(String status, String message, String cardId, String studentNom, Counts counts) {
            this(status, message, cardId, studentNom, counts, 0);
        }

        public ScanOutcome(String status, String message, String cardId, String studentNom, Counts counts, int lateMinutes) {
            this.status = status;
            this.message = message;
            this.cardId = cardId;
            this.studentNom = studentNom;
            this.counts = counts;
            this.lateMinutes = lateMinutes;
        }

        public boolean isLate() {
            return lateMinutes > 0;
        }
    }

    /** Résultat de POST /attendance-sessions/{id}/exit-scan (v4). */
    public static final class ExitOutcome {
        public final String status;  // left, already_left, not_present, unknown_card, not_registered, session_closed, exit_disabled
        public final String message;
        public final String studentNom;
        public final int earlyLeaveMinutes; // 0 si pas de départ anticipé
        public final Counts counts;

        public ExitOutcome(String status, String message, String studentNom, int earlyLeaveMinutes, Counts counts) {
            this.status = status;
            this.message = message;
            this.studentNom = studentNom;
            this.earlyLeaveMinutes = earlyLeaveMinutes;
            this.counts = counts;
        }

        public boolean isRecorded() {
            return "left".equals(status) || "already_left".equals(status);
        }
    }
}
