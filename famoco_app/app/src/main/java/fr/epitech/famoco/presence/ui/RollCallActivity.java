package fr.epitech.famoco.presence.ui;

import android.app.AlertDialog;
import android.content.Context;
import android.content.DialogInterface;
import android.content.Intent;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.ImageView;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.List;
import java.util.TimeZone;

import fr.epitech.famoco.presence.DebugTools;
import fr.epitech.famoco.presence.Feedback;
import fr.epitech.famoco.presence.Health;
import fr.epitech.famoco.presence.OfflineStore;
import fr.epitech.famoco.presence.R;
import fr.epitech.famoco.presence.api.ApiClient;
import fr.epitech.famoco.presence.api.ApiException;
import fr.epitech.famoco.presence.api.Models;
import fr.epitech.famoco.presence.logic.OfflineFlush;
import fr.epitech.famoco.presence.logic.OfflineQueue;
import fr.epitech.famoco.presence.logic.ScanDebouncer;
import fr.epitech.famoco.presence.logic.ScanDisplay;
import fr.epitech.famoco.presence.logic.TextSearch;
import fr.epitech.famoco.presence.logic.Times;
import fr.epitech.famoco.presence.reader.CardReader;
import fr.epitech.famoco.presence.reader.IntentCardReader;

/**
 * Écrans 3, 4 et 6 : appel en cours, résultat de scan, confirmation de fin.
 * Boucle principale : carte -> POST /attendance-sessions/{id}/scan -> résultat 2,5 s -> carte suivante.
 *
 * Hors ligne : si le serveur ne répond pas, la carte est gardée avec son heure de lecture (OfflineStore) et
 * l'étudiant voit « enregistrée hors ligne ». Pendant OFFLINE_MODE_MS après une coupure, les cartes suivantes
 * sont mises en file directement (pas d'attente du délai réseau à chaque étudiant). La file est renvoyée toutes
 * les 15 s, et vidée avant de terminer l'appel : on ne termine jamais un appel avec des cartes non transmises.
 */
public class RollCallActivity extends BaseActivity implements CardReader.Listener {
    private static final String EXTRA_SESSION_ID = "session_id";
    private static final long RESULT_DISPLAY_MS = 2500;
    private static final long REFRESH_MS = 15000; // un autre terminal de la salle peut scanner dans le même appel
    private static final long SAME_CARD_WINDOW_MS = 2500;
    private static final long OFFLINE_MODE_MS = 30000;

    private final ScanDebouncer debouncer = new ScanDebouncer(SAME_CARD_WINDOW_MS);
    private final Runnable backToIdle = new Runnable() {
        @Override
        public void run() {
            showIdle();
        }
    };
    private final Runnable periodicRefresh = new Runnable() {
        @Override
        public void run() {
            flushQueue(null); // envoie d'abord les scans hors ligne, puis relit l'état
            refresh(false);
            sendHealth();
            ui.postDelayed(this, REFRESH_MS);
        }
    };

    private int sessionId;
    private Models.SessionState session;
    private CardReader reader;
    private Feedback feedback;
    private String readerProblem;
    private boolean closing;
    private boolean exitMode;         // v4 : les cartes présentées pointent la SORTIE
    private BadgePrompt badge;        // v4 : badge encadrant (terminer, valider sans carte)
    private Button exitButton;
    private boolean leaving;          // résumé en cours d'ouverture (appel terminé ailleurs)
    private boolean flushing;
    private final List<Runnable> afterFlush = new ArrayList<Runnable>(); // à lancer quand l'envoi en cours finit
    private long offlineSince;        // 0 = en ligne ; sinon heure (elapsedRealtime) de la dernière coupure

    private View resultPanel;
    private ImageView resultIcon;
    private TextView title, subtitle, registered, present, pending, resultTitle, resultName, resultMessage, readerStatus;
    private Button finishButton;

    public static Intent intent(Context context, int sessionId) {
        return new Intent(context, RollCallActivity.class).putExtra(EXTRA_SESSION_ID, sessionId)
                .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP);
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_roll_call);
        sessionId = getIntent().getIntExtra(EXTRA_SESSION_ID, 0);
        title = (TextView) findViewById(R.id.call_title);
        subtitle = (TextView) findViewById(R.id.call_subtitle);
        registered = (TextView) findViewById(R.id.count_registered);
        present = (TextView) findViewById(R.id.count_present);
        pending = (TextView) findViewById(R.id.count_pending);
        resultPanel = findViewById(R.id.result_panel);
        resultIcon = (ImageView) findViewById(R.id.result_icon);
        resultTitle = (TextView) findViewById(R.id.result_title);
        resultName = (TextView) findViewById(R.id.result_name);
        resultMessage = (TextView) findViewById(R.id.result_message);
        readerStatus = (TextView) findViewById(R.id.reader_status);
        finishButton = (Button) findViewById(R.id.call_finish);
        feedback = new Feedback(this);
        reader = DebugTools.createCardReader(this); // release : lecteur NFC seul ; debug : NFC + simulateur
        DebugTools.attachPanel(this, (ViewGroup) findViewById(R.id.debug_container), reader);

        badge = new BadgePrompt(this);
        exitButton = (Button) findViewById(R.id.call_exit_mode);
        exitButton.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                setExitMode(!exitMode);
            }
        });
        findViewById(R.id.call_manual).setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                askManualStudent();
            }
        });
        findViewById(R.id.call_list).setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                showList();
            }
        });
        finishButton.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                confirmFinish();
            }
        });
        showIdle();
    }

    @Override
    protected void onResume() {
        super.onResume();
        reader.start(this);
        updateStatusLine();
        flushQueue(null);
        refresh(true);
        ui.postDelayed(periodicRefresh, REFRESH_MS);
    }

    @Override
    protected void onPause() {
        super.onPause();
        badge.cancel();
        reader.stop();
        ui.removeCallbacks(periodicRefresh);
    }

    @Override
    protected void onDestroy() {
        ui.removeCallbacksAndMessages(null);
        feedback.release();
        super.onDestroy();
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        if (badge.handleIntent(intent)) return; // carte présentée pour la fenêtre « badge encadrant »
        if (reader instanceof IntentCardReader) ((IntentCardReader) reader).handleIntent(intent);
    }

    @Override
    public void onBackPressed() {
        // Quitter l'écran ne termine pas l'appel : il reste ouvert et peut être repris.
        new AlertDialog.Builder(this)
                .setTitle(R.string.leave_title)
                .setMessage(R.string.leave_message)
                .setNegativeButton(R.string.stay, null)
                .setPositiveButton(R.string.leave, new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface dialog, int which) {
                        restartFromInit();
                    }
                })
                .show();
    }

    // ------------------------------------------------------------------ état de la session

    private void refresh(final boolean reportErrors) {
        final ApiClient api = config.api();
        runAsync(new Task<Models.SessionState>() {
            @Override
            public Models.SessionState run() throws ApiException {
                return api.session(sessionId);
            }
        }, new Callback<Models.SessionState>() {
            @Override
            public void onSuccess(Models.SessionState state) {
                offlineSince = 0;
                apply(state);
            }

            @Override
            public void onError(ApiException error) {
                if (OfflineQueue.shouldQueue(error)) offlineSince = SystemClock.elapsedRealtime();
                if (reportErrors) readerStatus.setText(error.getMessage());
            }
        });
    }

    private void apply(Models.SessionState state) {
        session = state;
        title.setText(state.activityNom);
        subtitle.setText(getString(R.string.call_subtitle, state.salle,
                Times.range(state.startsAt, state.endsAt, TimeZone.getDefault())));
        applyCounts(state.counts);
        exitButton.setVisibility(state.exitScan ? View.VISIBLE : View.GONE);
        if (!state.exitScan && exitMode) setExitMode(false);
        if (!state.isOpen() && !closing && !leaving) {
            // Terminé depuis un autre terminal : on transmet d'abord les cartes lues hors ligne (le serveur les
            // ajoute en correction si elles ont été lues avant la fin), puis on affiche le résumé.
            leaving = true;
            flushQueue(new Runnable() {
                @Override
                public void run() {
                    startActivity(SummaryActivity.intent(RollCallActivity.this, sessionId));
                    finish();
                }
            });
        }
    }

    private void applyCounts(Models.Counts counts) {
        registered.setText(String.valueOf(counts.registered));
        present.setText(String.valueOf(counts.present));
        pending.setText(String.valueOf(counts.pending));
    }

    // ------------------------------------------------------------------ scans

    @Override
    public void onCardDetected(final String cardId) {
        if (closing || leaving || !debouncer.accept(cardId, SystemClock.elapsedRealtime())) return;
        ui.removeCallbacks(backToIdle);
        if (exitMode) {
            exitScan(cardId);
            return;
        }
        final long readAt = System.currentTimeMillis();
        if (OfflineStore.contains(this, sessionId, cardId)) {
            showQueued(getString(R.string.scan_queued_already));
            return;
        }
        if (offlineSince != 0 && SystemClock.elapsedRealtime() - offlineSince < OFFLINE_MODE_MS) {
            queueScan(cardId, readAt); // réseau coupé il y a peu : pas d'attente inutile du délai réseau
            return;
        }
        showResult(R.color.processing, R.drawable.ic_nfc, getString(R.string.scan_checking), "", "");
        final ApiClient api = config.api();
        runAsync(new Task<Models.ScanOutcome>() {
            @Override
            public Models.ScanOutcome run() throws ApiException {
                return api.scan(sessionId, cardId);
            }
        }, new Callback<Models.ScanOutcome>() {
            @Override
            public void onSuccess(Models.ScanOutcome outcome) {
                offlineSince = 0;
                showOutcome(outcome);
            }

            @Override
            public void onError(ApiException error) {
                if (OfflineQueue.shouldQueue(error)) {
                    offlineSince = SystemClock.elapsedRealtime();
                    queueScan(cardId, readAt);
                    return;
                }
                debouncer.forget(); // l'étudiant peut représenter sa carte immédiatement
                showResult(R.color.offline, R.drawable.ic_warning, getString(R.string.scan_not_saved), "", error.getMessage());
                feedback.failure();
                ui.postDelayed(backToIdle, RESULT_DISPLAY_MS * 2);
            }
        });
    }

    @Override
    public void onReaderStatus(String problem) {
        readerProblem = problem;
        updateStatusLine();
    }

    // ------------------------------------------------------------------ hors ligne

    private void queueScan(String cardId, long readAt) {
        if (OfflineStore.add(this, sessionId, cardId, readAt)) {
            showQueued(getString(R.string.scan_queued_detail));
        } else if (OfflineStore.contains(this, sessionId, cardId)) {
            showQueued(getString(R.string.scan_queued_already));
        } else { // file pleine ou identifiant inutilisable
            debouncer.forget();
            showResult(R.color.offline, R.drawable.ic_warning, getString(R.string.scan_not_saved), "",
                    getString(R.string.scan_queue_full));
            feedback.failure();
            ui.postDelayed(backToIdle, RESULT_DISPLAY_MS * 2);
        }
        updateStatusLine();
    }

    private void showQueued(String detail) {
        showResult(R.color.queued, R.drawable.ic_ok, getString(R.string.scan_queued), "", detail);
        feedback.success(); // l'étudiant peut entrer : sa lecture est conservée sur le terminal
        ui.postDelayed(backToIdle, RESULT_DISPLAY_MS);
    }

    private void updateStatusLine() {
        int waiting = OfflineStore.size(this);
        String queueText = waiting == 0 ? "" : getString(R.string.queue_status, waiting);
        String problem = readerProblem == null ? "" : readerProblem;
        readerStatus.setText(problem.isEmpty() ? queueText : queueText.isEmpty() ? problem : problem + "\n" + queueText);
    }

    /**
     * Renvoie les cartes lues hors ligne (tous appels confondus, dans l'ordre de lecture). Exécuté sur le thread
     * réseau de l'écran : les scans en direct demandés ensuite partent après. then (facultatif) est appelé à la fin,
     * même si une partie de la file n'a pas pu partir.
     */
    private void flushQueue(final Runnable then) {
        if (flushing) { // un envoi est déjà en cours : on attend sa fin plutôt que de passer devant
            if (then != null) afterFlush.add(then);
            return;
        }
        if (OfflineStore.size(this) == 0) {
            if (then != null) then.run();
            return;
        }
        flushing = true;
        if (then != null) afterFlush.add(then);
        final ApiClient api = config.api();
        final OfflineFlush.Store store = OfflineStore.asStore(this);
        runAsync(new Task<OfflineFlush.Result>() {
            @Override
            public OfflineFlush.Result run() {
                return OfflineFlush.run(api, store, sessionId);
            }
        }, new Callback<OfflineFlush.Result>() {
            @Override
            public void onSuccess(OfflineFlush.Result result) {
                flushing = false;
                if (!result.interrupted) offlineSince = 0;
                else offlineSince = SystemClock.elapsedRealtime();
                if (result.lastForSession != null) applyCounts(result.lastForSession.counts);
                if (result.sent > 0) toast(getString(R.string.queue_sent, result.sent));
                if (result.refused > 0) showError(getString(R.string.queue_refused_title), getString(R.string.queue_refused, result.refused));
                updateStatusLine();
                runAfterFlush();
            }

            @Override
            public void onError(ApiException error) { // non utilisé : les erreurs sont traitées carte par carte
                flushing = false;
                runAfterFlush();
            }
        });
    }

    private void runAfterFlush() {
        List<Runnable> waiting = new ArrayList<Runnable>(afterFlush);
        afterFlush.clear();
        for (Runnable action : waiting) action.run();
    }

    private void showOutcome(Models.ScanOutcome outcome) {
        applyCounts(outcome.counts);
        ScanDisplay.Kind kind = ScanDisplay.of(outcome.status);
        String name = outcome.studentNom != null ? outcome.studentNom : "";
        switch (kind) {
            case ACCEPTED:
                showResult(R.color.ok, R.drawable.ic_ok,
                        getString(outcome.isLate() ? R.string.scan_accepted_late : R.string.scan_accepted), name, outcome.message);
                break;
            case ALREADY_SCANNED:
                showResult(R.color.warning, R.drawable.ic_warning, getString(R.string.scan_already), name, outcome.message);
                break;
            case NOT_REGISTERED:
                showResult(R.color.warning, R.drawable.ic_warning, getString(R.string.scan_not_registered), name, outcome.message);
                break;
            case SESSION_CLOSED:
                showResult(R.color.offline, R.drawable.ic_error, getString(R.string.scan_session_closed), name, outcome.message);
                refresh(false); // bascule sur le résumé
                break;
            default:
                showResult(R.color.error, R.drawable.ic_error, getString(R.string.scan_unknown), "",
                        getString(R.string.scan_unknown_detail, outcome.cardId));
                break;
        }
        if (ScanDisplay.isSuccess(kind)) feedback.success();
        else feedback.failure();
        ui.postDelayed(backToIdle, RESULT_DISPLAY_MS);
    }

    private void showIdle() {
        if (exitMode) {
            showResult(R.color.exit_mode, R.drawable.ic_nfc, getString(R.string.scan_idle_exit), "",
                    readerProblem == null ? getString(R.string.scan_idle_exit_hint) : "");
            return;
        }
        showResult(R.color.idle, R.drawable.ic_nfc, getString(R.string.scan_idle), "",
                readerProblem == null ? getString(R.string.scan_idle_hint) : "");
    }

    // ------------------------------------------------------------------ v4 : santé, sortie, sans carte

    private void sendHealth() {
        final ApiClient api = config.api();
        final android.content.Context context = getApplicationContext();
        runAsync(new Task<Boolean>() {
            @Override
            public Boolean run() {
                Health.maybeSend(context, api); // au plus toutes les 5 min, erreurs ignorées
                return Boolean.TRUE;
            }
        }, new Callback<Boolean>() {
            @Override
            public void onSuccess(Boolean ignored) {
            }

            @Override
            public void onError(ApiException error) {
            }
        });
    }

    private void setExitMode(boolean on) {
        exitMode = on;
        exitButton.setText(on ? R.string.exit_mode_off : R.string.exit_mode_on);
        debouncer.forget();
        ui.removeCallbacks(backToIdle);
        showIdle();
    }

    private void exitScan(final String cardId) {
        showResult(R.color.processing, R.drawable.ic_nfc, getString(R.string.scan_checking), "", "");
        final ApiClient api = config.api();
        runAsync(new Task<Models.ExitOutcome>() {
            @Override
            public Models.ExitOutcome run() throws ApiException {
                return api.exitScan(sessionId, cardId);
            }
        }, new Callback<Models.ExitOutcome>() {
            @Override
            public void onSuccess(Models.ExitOutcome outcome) {
                showExitOutcome(outcome);
            }

            @Override
            public void onError(ApiException error) {
                debouncer.forget(); // les sorties ne sont pas mises en file : l'étudiant rebadge
                showResult(R.color.offline, R.drawable.ic_warning, getString(R.string.exit_not_saved), "", error.getMessage());
                feedback.failure();
                ui.postDelayed(backToIdle, RESULT_DISPLAY_MS * 2);
            }
        });
    }

    private void showExitOutcome(Models.ExitOutcome outcome) {
        applyCounts(outcome.counts);
        String name = outcome.studentNom != null ? outcome.studentNom : "";
        if ("left".equals(outcome.status) && outcome.earlyLeaveMinutes > 0) {
            showResult(R.color.warning, R.drawable.ic_warning, getString(R.string.exit_early), name, outcome.message);
        } else if ("left".equals(outcome.status)) {
            showResult(R.color.ok, R.drawable.ic_ok, getString(R.string.exit_ok), name, outcome.message);
        } else if ("unknown_card".equals(outcome.status)) {
            showResult(R.color.error, R.drawable.ic_error, getString(R.string.scan_unknown), "", outcome.message);
        } else if ("session_closed".equals(outcome.status) || "exit_disabled".equals(outcome.status)) {
            showResult(R.color.offline, R.drawable.ic_error, getString(R.string.exit_refused), name, outcome.message);
            if ("exit_disabled".equals(outcome.status)) setExitMode(false);
            refresh(false);
        } else { // already_left, not_present, not_registered
            showResult(R.color.warning, R.drawable.ic_warning, getString(R.string.exit_refused), name, outcome.message);
        }
        if (outcome.isRecorded()) feedback.success();
        else feedback.failure();
        ui.postDelayed(backToIdle, RESULT_DISPLAY_MS);
    }

    /** Carte oubliée : l'encadrant cherche l'étudiant parmi les non-scannés, puis badge si le serveur l'exige. */
    private void askManualStudent() {
        if (session == null) {
            refresh(true);
            return;
        }
        final android.widget.EditText search = new android.widget.EditText(this);
        search.setHint(R.string.manual_search_hint);
        search.setSingleLine(true);
        new AlertDialog.Builder(this)
                .setTitle(R.string.manual_title)
                .setMessage(R.string.manual_search_message)
                .setView(search)
                .setNegativeButton(R.string.cancel, null)
                .setPositiveButton(R.string.manual_search, new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface dialog, int which) {
                        chooseManualStudent(search.getText().toString());
                    }
                })
                .show();
    }

    private void chooseManualStudent(String query) {
        final List<Models.StudentRecord> matches = new ArrayList<Models.StudentRecord>();
        String wanted = TextSearch.fold(query);
        for (Models.StudentRecord r : session.records) {
            if (r.isPending() && TextSearch.fold(r.nom).contains(wanted)) matches.add(r);
        }
        if (matches.isEmpty()) {
            toast(getString(R.string.manual_none));
            return;
        }
        String[] names = new String[matches.size()];
        for (int i = 0; i < names.length; i++) names[i] = matches.get(i).nom;
        new AlertDialog.Builder(this)
                .setTitle(R.string.manual_choose)
                .setItems(names, new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface dialog, int which) {
                        confirmManual(matches.get(which));
                    }
                })
                .setNegativeButton(R.string.cancel, null)
                .show();
    }

    private void confirmManual(final Models.StudentRecord student) {
        if (!session.badgeRequired) {
            sendManual(student, null);
            return;
        }
        reader.stop(); // la prochaine carte est le badge de l'encadrant, pas un étudiant
        badge.show(getString(R.string.badge_reason_manual, student.nom), new BadgePrompt.Callback() {
            @Override
            public void onBadge(String cardId) {
                reader.start(RollCallActivity.this);
                sendManual(student, cardId);
            }
        }, new Runnable() {
            @Override
            public void run() {
                reader.start(RollCallActivity.this);
            }
        });
    }

    private void sendManual(final Models.StudentRecord student, final String supervisorCard) {
        ui.removeCallbacks(backToIdle);
        showResult(R.color.processing, R.drawable.ic_nfc, getString(R.string.scan_checking), student.nom, "");
        final ApiClient api = config.api();
        runAsync(new Task<Models.ScanOutcome>() {
            @Override
            public Models.ScanOutcome run() throws ApiException {
                return api.manualPresence(sessionId, student.studentId, supervisorCard);
            }
        }, new Callback<Models.ScanOutcome>() {
            @Override
            public void onSuccess(Models.ScanOutcome outcome) {
                showOutcome(outcome);
                refresh(false);
            }

            @Override
            public void onError(ApiException error) {
                showResult(R.color.offline, R.drawable.ic_warning, getString(R.string.manual_failed), student.nom,
                        error.getMessage());
                feedback.failure();
                ui.postDelayed(backToIdle, RESULT_DISPLAY_MS * 2);
            }
        });
    }

    private void showResult(int color, int icon, String titleText, String name, String messageText) {
        resultPanel.setBackgroundColor(getColor(color));
        resultIcon.setImageResource(icon);
        resultTitle.setText(titleText);
        resultName.setText(name);
        resultName.setVisibility(name.isEmpty() ? View.GONE : View.VISIBLE);
        resultMessage.setText(messageText);
    }

    // ------------------------------------------------------------------ liste et fin d'appel

    private void showList() {
        if (session == null) return;
        List<String> lines = new ArrayList<String>();
        for (Models.StudentRecord r : session.records) {
            lines.add((r.isPresent() ? "✓  " : "○  ") + r.nom
                    + (r.lateMinutes > 0 ? getString(R.string.list_late, r.lateMinutes) : "")
                    + ("manual".equals(r.method) ? getString(R.string.list_manual) : "")
                    + (r.leftAt != null ? getString(R.string.list_left) : ""));
        }
        new AlertDialog.Builder(this)
                .setTitle(getString(R.string.list_title, session.counts.present, session.counts.registered))
                .setItems(lines.toArray(new String[0]), null)
                .setPositiveButton(R.string.close_dialog, null)
                .show();
        refresh(false);
    }

    private void confirmFinish() {
        if (session == null) {
            refresh(true);
            return;
        }
        Models.Counts c = session.counts;
        new AlertDialog.Builder(this)
                .setTitle(R.string.finish_title)
                .setMessage(getString(R.string.finish_message, c.present, c.pending))
                .setNegativeButton(R.string.cancel_upper, null)
                .setPositiveButton(R.string.finish_confirm, new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface dialog, int which) {
                        finishCall();
                    }
                })
                .show();
    }

    private void finishCall() {
        closing = true;
        finishButton.setEnabled(false);
        reader.stop(); // plus aucun scan pendant la clôture
        // Les cartes lues hors ligne partent AVANT la clôture : sinon ces étudiants seraient comptés absents.
        flushQueue(new Runnable() {
            @Override
            public void run() {
                int waiting = OfflineStore.sizeFor(RollCallActivity.this, sessionId);
                if (waiting == 0 && session != null && session.badgeRequired) {
                    badge.show(getString(R.string.badge_reason_close), new BadgePrompt.Callback() {
                        @Override
                        public void onBadge(String cardId) {
                            closeOnServer(cardId);
                        }
                    }, new Runnable() {
                        @Override
                        public void run() { // fenêtre fermée sans badge : l'appel reste ouvert
                            closing = false;
                            finishButton.setEnabled(true);
                            reader.start(RollCallActivity.this);
                        }
                    });
                    return;
                }
                if (waiting == 0) {
                    closeOnServer(null);
                    return;
                }
                closing = false;
                finishButton.setEnabled(true);
                reader.start(RollCallActivity.this);
                showError(getString(R.string.finish_queue_title), getString(R.string.finish_queue_pending, waiting));
            }
        });
    }

    private void closeOnServer(final String supervisorCard) {
        final ApiClient api = config.api();
        runAsync(new Task<Models.SessionState>() {
            @Override
            public Models.SessionState run() throws ApiException {
                return api.close(sessionId, supervisorCard); // idempotent : peut être relancé après une erreur réseau
            }
        }, new Callback<Models.SessionState>() {
            @Override
            public void onSuccess(Models.SessionState state) {
                startActivity(SummaryActivity.intent(RollCallActivity.this, sessionId));
                finish();
            }

            @Override
            public void onError(ApiException error) {
                closing = false;
                finishButton.setEnabled(true);
                reader.start(RollCallActivity.this);
                showError(getString(R.string.finish_failed), error.getMessage() + "\n\n" + getString(R.string.finish_failed_hint));
            }
        });
    }
}
