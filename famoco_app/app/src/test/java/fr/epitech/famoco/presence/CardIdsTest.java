package fr.epitech.famoco.presence;

import org.junit.Test;

import fr.epitech.famoco.presence.reader.CardIds;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;

public class CardIdsTest {
    @Test
    public void uidIsUppercaseHexWithoutSeparator() {
        assertEquals("04A1B2FF00", CardIds.fromUid(new byte[]{0x04, (byte) 0xA1, (byte) 0xB2, (byte) 0xFF, 0x00}));
    }

    @Test
    public void emptyUidIsRejected() {
        assertNull(CardIds.fromUid(new byte[0]));
        assertNull(CardIds.fromUid(null));
    }

    @Test
    public void typedIdIsTrimmedButCaseKept() {
        assertEquals("DEMO-card-001", CardIds.normalize("  DEMO-card-001 "));
        assertNull(CardIds.normalize("   "));
        assertNull(CardIds.normalize(null));
    }
}
