package fr.epitech.famoco.presence.reader;

import android.content.Intent;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/** Plusieurs lecteurs actifs en même temps (build debug : NFC réel + lecteur simulé). */
public final class CompositeCardReader implements IntentCardReader {
    private final List<CardReader> readers;

    public CompositeCardReader(CardReader... readers) {
        this.readers = new ArrayList<CardReader>(Arrays.asList(readers));
    }

    public <T extends CardReader> T find(Class<T> type) {
        for (CardReader reader : readers) {
            if (type.isInstance(reader)) return type.cast(reader);
        }
        return null;
    }

    @Override
    public void start(Listener listener) {
        for (CardReader reader : readers) reader.start(listener);
    }

    @Override
    public void stop() {
        for (CardReader reader : readers) reader.stop();
    }

    @Override
    public boolean handleIntent(Intent intent) {
        for (CardReader reader : readers) {
            if (reader instanceof IntentCardReader && ((IntentCardReader) reader).handleIntent(intent)) return true;
        }
        return false;
    }
}
