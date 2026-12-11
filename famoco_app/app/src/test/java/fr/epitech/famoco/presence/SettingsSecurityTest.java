package fr.epitech.famoco.presence;

import org.junit.Test;

import fr.epitech.famoco.presence.logic.PinGuard;
import fr.epitech.famoco.presence.logic.SettingsRules;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/** v6 (audit de sécurité) : réglages du terminal. */
public class SettingsSecurityTest {
    private static final String TOKEN = "fmc_1_Qm9uam91ciEgQ2VjaSBlc3QgdW4gZXhlbXBsZSBmYWN0aWY";

    @Test
    public void storedTokenIsNeverSentToANewAddress() {
        // Même adresse, champ vide : on garde le jeton.
        assertEquals(TOKEN, SettingsRules.resolveToken("https://famoco.campus", TOKEN, "https://famoco.campus/", ""));
        // Adresse remplacée par celle d'un inconnu : le jeton enregistré n'est pas réutilisé (TESTER ne le révèle pas).
        assertNull(SettingsRules.resolveToken("https://famoco.campus", TOKEN, "https://pirate.example", ""));
        assertNull(SettingsRules.resolveToken("https://famoco.campus", TOKEN, "https://famoco.campus.pirate.example", null));
        // Jeton ressaisi : accepté, quelle que soit l'adresse.
        assertEquals("fmc_2_x", SettingsRules.resolveToken("https://famoco.campus", TOKEN, "https://autre.campus", " fmc_2_x "));
        // Aucun jeton enregistré : rien à protéger.
        assertEquals("", SettingsRules.resolveToken("", "", "https://famoco.campus", ""));
    }

    @Test
    public void httpsIsMandatoryOutsideDevelopmentBuilds() {
        assertNull(SettingsRules.checkUrl("https://famoco.campus", false));
        assertNotNull(SettingsRules.checkUrl("http://10.0.0.12:8000", false));   // release
        assertNull(SettingsRules.checkUrl("http://10.0.2.2:8000", true));       // debug (émulateur)
        assertNotNull(SettingsRules.checkUrl("https://", false));
        assertNotNull(SettingsRules.checkUrl("ftp://famoco.campus", true));
        assertNotNull(SettingsRules.checkUrl(null, true));
    }

    @Test
    public void pinIsMandatoryOutsideDevelopmentBuilds() {
        assertNull(SettingsRules.checkPin("", false));
        assertNotNull(SettingsRules.checkPin("", true));
        assertNotNull(SettingsRules.checkPin("1234", true));
        assertNotNull(SettingsRules.checkPin("12a456", true));
        assertNull(SettingsRules.checkPin("482913", true));
    }

    @Test
    public void wrongPinsLockTheSettings() {
        long now = 1_000_000L;
        PinGuard guard = PinGuard.reset();
        for (int i = 0; i < PinGuard.MAX_FAILURES - 1; i++) guard = guard.afterFailure(now);
        assertFalse(guard.isLocked(now));
        assertEquals(1, guard.attemptsLeft());
        guard = guard.afterFailure(now);                       // 5ᵉ erreur
        assertTrue(guard.isLocked(now));
        assertEquals(5, guard.remainingMinutes(now));
        assertFalse(guard.isLocked(now + PinGuard.LOCK_MS));
        for (int i = 0; i < PinGuard.MAX_FAILURES; i++) guard = guard.afterFailure(now + PinGuard.LOCK_MS);
        assertEquals(10, guard.remainingMinutes(now + PinGuard.LOCK_MS)); // 2ᵉ série : verrou doublé
        PinGuard many = new PinGuard(PinGuard.MAX_FAILURES * 40 - 1, 0L).afterFailure(now);
        assertEquals(60, many.remainingMinutes(now));          // plafonné à 1 h
        assertFalse(PinGuard.reset().isLocked(now));
    }
}
