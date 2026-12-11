package fr.epitech.famoco.presence;

import org.junit.Test;

import java.util.ArrayList;
import java.util.List;

import fr.epitech.famoco.presence.reader.CardReader;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

public class MockCardReaderTest {
    static final class Recorder implements CardReader.Listener {
        final List<String> cards = new ArrayList<String>();

        @Override
        public void onCardDetected(String cardId) {
            cards.add(cardId);
        }

        @Override
        public void onReaderStatus(String problem) {
        }
    }

    @Test
    public void deliversCardsOnlyWhileStarted() {
        MockCardReader mock = new MockCardReader();
        Recorder recorder = new Recorder();
        assertFalse(mock.simulate("DEMO-CARD-001")); // pas démarré
        mock.start(recorder);
        assertTrue(mock.simulate("  DEMO-CARD-001 "));
        assertFalse(mock.simulate("   "));
        mock.stop();
        assertFalse(mock.simulate("DEMO-CARD-002"));
        assertEquals(1, recorder.cards.size());
        assertEquals("DEMO-CARD-001", recorder.cards.get(0));
    }
}
