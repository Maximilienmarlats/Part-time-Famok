package fr.epitech.famoco.presence;

import org.junit.Test;

import java.util.TimeZone;

import fr.epitech.famoco.presence.logic.Times;

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;

public class TimesTest {
    private static final TimeZone REUNION = TimeZone.getTimeZone("Indian/Reunion");
    private static final TimeZone PARIS = TimeZone.getTimeZone("Europe/Paris");

    @Test
    public void parsesServerFormats() {
        long base = Times.parse("2026-10-05T05:00:00Z");
        assertEquals(base, Times.parse("2026-10-05T05:00:00.000000Z"));
        assertEquals(base + 123, Times.parse("2026-10-05T05:00:00.123456Z"));
        assertEquals(base, Times.parse("2026-10-05T09:00:00+04:00"));
        assertEquals(base, Times.parse("2026-10-05T03:00:00-02:00"));
        assertEquals("2026-10-05T05:00:00Z", Times.utcIso(base));
    }

    @Test(expected = IllegalArgumentException.class)
    public void rejectsGarbage() {
        Times.parse("hier");
    }

    @Test
    public void displaysLocalHours() {
        assertEquals("09:00 – 11:00", Times.range("2026-10-05T05:00:00Z", "2026-10-05T07:00:00Z", REUNION));
    }

    @Test
    public void dayWindowIsLocalMidnightToMidnightInUtc() {
        long now = Times.parse("2026-10-05T05:30:00Z");
        assertArrayEquals(new String[]{"2026-10-04T20:00:00Z", "2026-10-05T20:00:00Z"}, Times.dayWindow(now, 0, REUNION));
        assertArrayEquals(new String[]{"2026-10-05T20:00:00Z", "2026-10-06T20:00:00Z"}, Times.dayWindow(now, 1, REUNION));
    }

    @Test
    public void dayWindowHandlesDaylightSavingDays() {
        long now = Times.parse("2026-03-29T10:00:00Z"); // passage à l'heure d'été : journée de 23 h
        assertArrayEquals(new String[]{"2026-03-28T23:00:00Z", "2026-03-29T22:00:00Z"}, Times.dayWindow(now, 0, PARIS));
    }
}
