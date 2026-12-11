package fr.epitech.famoco.presence.logic;

/**
 * Limite les essais du code d'accès aux réglages (Java pur, testé sur JVM) : après 5 codes faux, verrou de 5 minutes,
 * doublé à chaque nouvelle série de 5 (1 h au plus). Un bon code remet le compteur à zéro. Sans cette limite, un code
 * à 6 chiffres se trouve en essayant patiemment.
 */
public final class PinGuard {
    public static final int MAX_FAILURES = 5;
    public static final long LOCK_MS = 5 * 60 * 1000L;
    public static final long MAX_LOCK_MS = 60 * 60 * 1000L;

    public final int failures;
    public final long lockedUntil; // instant (ms) avant lequel aucun code n'est vérifié

    public PinGuard(int failures, long lockedUntil) {
        this.failures = Math.max(0, failures);
        this.lockedUntil = lockedUntil;
    }

    public static PinGuard reset() {
        return new PinGuard(0, 0L);
    }

    public boolean isLocked(long now) {
        return now < lockedUntil;
    }

    /** Minutes restantes (arrondi supérieur), 0 si pas de verrou. */
    public long remainingMinutes(long now) {
        return isLocked(now) ? (lockedUntil - now + 59999L) / 60000L : 0L;
    }

    /** Essais restants avant le prochain verrou. */
    public int attemptsLeft() {
        return MAX_FAILURES - failures % MAX_FAILURES;
    }

    public PinGuard afterFailure(long now) {
        int next = failures + 1;
        long until = lockedUntil;
        if (next % MAX_FAILURES == 0) {
            int series = Math.min(10, next / MAX_FAILURES - 1);
            until = now + Math.min(MAX_LOCK_MS, LOCK_MS << series);
        }
        return new PinGuard(next, until);
    }
}
