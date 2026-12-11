package fr.epitech.famoco.presence;

import org.junit.Test;

import fr.epitech.famoco.presence.logic.ScanDebouncer;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

public class ScanDebouncerTest {
    @Test
    public void sameCardIsIgnoredInsideWindowOnly() {
        ScanDebouncer d = new ScanDebouncer(2500);
        assertTrue(d.accept("A", 1000));
        assertFalse(d.accept("A", 2000));
        assertTrue(d.accept("A", 3600));
    }

    @Test
    public void otherCardIsAlwaysAccepted() {
        ScanDebouncer d = new ScanDebouncer(2500);
        assertTrue(d.accept("A", 1000));
        assertTrue(d.accept("B", 1001));
        assertTrue(d.accept("A", 1002)); // A n'est plus la dernière carte
    }

    @Test
    public void forgetAllowsImmediateRetryAfterNetworkError() {
        ScanDebouncer d = new ScanDebouncer(2500);
        assertTrue(d.accept("A", 1000));
        d.forget();
        assertTrue(d.accept("A", 1100));
        assertFalse(d.accept(null, 5000));
    }
}
