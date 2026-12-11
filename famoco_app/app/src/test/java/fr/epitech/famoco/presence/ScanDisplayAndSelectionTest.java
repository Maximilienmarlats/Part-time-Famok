package fr.epitech.famoco.presence;

import org.junit.Test;

import java.util.Arrays;
import java.util.Collections;

import fr.epitech.famoco.presence.api.Models;
import fr.epitech.famoco.presence.logic.ActivitySelection;
import fr.epitech.famoco.presence.logic.ScanDisplay;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

public class ScanDisplayAndSelectionTest {
    private static Models.RoomActivity activity(int id, boolean suggested, String status) {
        return new Models.RoomActivity(id, "A" + id, "2026-10-05T05:00:00Z", "2026-10-05T07:00:00Z", suggested, status == null ? 0 : id, status);
    }

    @Test
    public void onlyAcceptedIsASuccess() {
        assertTrue(ScanDisplay.isSuccess(ScanDisplay.of("accepted")));
        for (String s : new String[]{"already_scanned", "not_registered", "unknown_card", "session_closed", "nouveau_statut", null}) {
            assertFalse(s, ScanDisplay.isSuccess(ScanDisplay.of(s)));
        }
        assertEquals(ScanDisplay.Kind.UNKNOWN_CARD, ScanDisplay.of("nouveau_statut"));
    }

    @Test
    public void suggestedActivityIsPreselected() {
        assertEquals(1, ActivitySelection.defaultIndex(Arrays.asList(activity(1, false, null), activity(2, true, null))));
    }

    @Test
    public void noSuggestionMeansNoGuess() {
        assertEquals(-1, ActivitySelection.defaultIndex(Arrays.asList(activity(1, false, null), activity(2, false, null))));
        assertEquals(-1, ActivitySelection.defaultIndex(Collections.<Models.RoomActivity>emptyList()));
    }

    @Test
    public void closedCallCannotBeStartedOrPreselected() {
        Models.RoomActivity closed = activity(1, true, "closed");
        assertFalse(ActivitySelection.canStart(closed));
        assertEquals(-1, ActivitySelection.defaultIndex(Collections.singletonList(closed)));
        assertTrue(ActivitySelection.canStart(activity(2, false, "open")));
        assertFalse(ActivitySelection.canStart(null));
    }
}
