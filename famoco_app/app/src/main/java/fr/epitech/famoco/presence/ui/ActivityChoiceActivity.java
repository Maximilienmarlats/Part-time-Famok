package fr.epitech.famoco.presence.ui;

import android.app.AlertDialog;
import android.content.Context;
import android.content.DialogInterface;
import android.content.Intent;
import android.graphics.Color;
import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.AdapterView;
import android.widget.BaseAdapter;
import android.widget.Button;
import android.widget.ListView;
import android.widget.TextView;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.TimeZone;

import fr.epitech.famoco.presence.Health;
import fr.epitech.famoco.presence.R;
import fr.epitech.famoco.presence.api.ApiClient;
import fr.epitech.famoco.presence.api.ApiException;
import fr.epitech.famoco.presence.api.Models;
import fr.epitech.famoco.presence.logic.ActivitySelection;
import fr.epitech.famoco.presence.logic.Times;

/**
 * Écran 2 : choix de l'activité de la salle du terminal.
 * L'activité en cours (suggérée par l'API) est présélectionnée, mais l'utilisateur confirme toujours.
 * Tant que l'écran est affiché, le terminal demande toutes les 30 s la connexion automatique : dès qu'une activité
 * de la salle commence dans moins de 15 minutes, l'appel s'ouvre tout seul (voir POST /famocos/{id}/auto-connect).
 */
public class ActivityChoiceActivity extends BaseActivity {
    private static final String EXTRA_FAMOCO_NOM = "famoco_nom";
    private static final String EXTRA_SALLE = "salle";

    private final List<Models.RoomActivity> activities = new ArrayList<Models.RoomActivity>();
    private ActivityAdapter adapter;
    private ListView list;
    private TextView dayLabel, message;
    private Button startButton;
    private int dayOffset;
    private int selected = -1;
    private TextView autoInfo;
    private boolean visible;
    private BadgePrompt badge; // v4 : badge encadrant pour ouvrir un appel
    static final long AUTO_CONNECT_EVERY_MS = 30000;
    /** En attente du QR-code du responsable : on revérifie plus souvent pour ouvrir l'appel peu après son appui. */
    static final long AUTO_CONNECT_WAITING_QR_MS = 10000;
    private final Runnable autoTick = new Runnable() {
        @Override
        public void run() {
            autoConnect();
        }
    };

    public static Intent intent(Context context, Models.FamocoInfo famoco) {
        return new Intent(context, ActivityChoiceActivity.class)
                .putExtra(EXTRA_FAMOCO_NOM, famoco.nom).putExtra(EXTRA_SALLE, famoco.salle);
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_choice);
        badge = new BadgePrompt(this);
        TextView header = (TextView) findViewById(R.id.choice_header);
        header.setText(getString(R.string.terminal_header, getIntent().getStringExtra(EXTRA_FAMOCO_NOM),
                getIntent().getStringExtra(EXTRA_SALLE)));
        header.setOnLongClickListener(new View.OnLongClickListener() {
            @Override
            public boolean onLongClick(View v) {
                openSettingsProtected();
                return true;
            }
        });
        dayLabel = (TextView) findViewById(R.id.choice_day);
        message = (TextView) findViewById(R.id.choice_message);
        autoInfo = (TextView) findViewById(R.id.choice_auto);
        list = (ListView) findViewById(R.id.choice_list);
        startButton = (Button) findViewById(R.id.choice_start);
        adapter = new ActivityAdapter(this, activities);
        list.setAdapter(adapter);
        list.setOnItemClickListener(new AdapterView.OnItemClickListener() {
            @Override
            public void onItemClick(AdapterView<?> parent, View view, int position, long id) {
                select(position);
            }
        });
        findViewById(R.id.choice_prev).setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                dayOffset--;
                load();
            }
        });
        findViewById(R.id.choice_next).setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                dayOffset++;
                load();
            }
        });
        findViewById(R.id.choice_refresh).setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                load();
            }
        });
        startButton.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                confirmStart();
            }
        });
    }

    @Override
    protected void onResume() {
        super.onResume();
        visible = true;
        load(); // à chaque retour : état des appels à jour
        ui.removeCallbacks(autoTick);
        ui.post(autoTick);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        badge.handleIntent(intent); // carte NFC présentée pendant la fenêtre « badge encadrant »
    }

    @Override
    protected void onPause() {
        badge.cancel();
        visible = false;
        ui.removeCallbacks(autoTick); // plus d'interrogation quand l'écran n'est pas affiché
        super.onPause();
    }

    /** Connexion automatique ; en cas d'échec réseau, on réessaie au tour suivant sans fenêtre d'erreur. */
    private void autoConnect() {
        if (!visible) return;
        final ApiClient api = config.api();
        final android.content.Context context = getApplicationContext();
        runAsync(new Task<Models.AutoConnect>() {
            @Override
            public Models.AutoConnect run() throws ApiException {
                Health.maybeSend(context, api); // santé du parc, au plus toutes les 5 min
                return api.autoConnect();
            }
        }, new Callback<Models.AutoConnect>() {
            @Override
            public void onSuccess(Models.AutoConnect result) {
                if (!visible) return;
                if (result.hasSession()) {
                    toast(result.message);
                    startActivity(RollCallActivity.intent(ActivityChoiceActivity.this, result.session.id));
                    return;
                }
                if (result.needsBadge() || result.waitsForQrCode()) { // l'encadrant badge / le responsable scanne son QR-code
                    autoInfo.setText(result.message);
                    autoInfo.setVisibility(View.VISIBLE);
                } else if (result.connectAt != null && result.nextActivityNom != null) {
                    autoInfo.setText(getString(R.string.choice_auto_next,
                            Times.hourMinute(Times.parse(result.connectAt), TimeZone.getDefault()), result.nextActivityNom));
                    autoInfo.setVisibility(View.VISIBLE);
                } else {
                    autoInfo.setVisibility(View.GONE);
                }
                ui.postDelayed(autoTick, result.waitsForQrCode() ? AUTO_CONNECT_WAITING_QR_MS : AUTO_CONNECT_EVERY_MS);
            }

            @Override
            public void onError(ApiException error) {
                if (visible) ui.postDelayed(autoTick, AUTO_CONNECT_EVERY_MS);
            }
        });
    }

    private void load() {
        long now = System.currentTimeMillis();
        final TimeZone zone = TimeZone.getDefault();
        final String[] window = Times.dayWindow(now, dayOffset, zone);
        SimpleDateFormat format = new SimpleDateFormat("EEEE d MMMM", Locale.FRANCE);
        String date = format.format(new Date(Times.startOfDay(now, dayOffset, zone)));
        dayLabel.setText(dayOffset == 0 ? getString(R.string.choice_today, date) : date);
        message.setText(R.string.loading);
        message.setVisibility(View.VISIBLE);
        startButton.setEnabled(false);
        final ApiClient api = config.api();
        runAsync(new Task<List<Models.RoomActivity>>() {
            @Override
            public List<Models.RoomActivity> run() throws ApiException {
                return api.activities(window[0], window[1]);
            }
        }, new Callback<List<Models.RoomActivity>>() {
            @Override
            public void onSuccess(List<Models.RoomActivity> result) {
                activities.clear();
                activities.addAll(result);
                adapter.notifyDataSetChanged();
                message.setText(R.string.choice_empty);
                message.setVisibility(result.isEmpty() ? View.VISIBLE : View.GONE);
                select(dayOffset == 0 ? ActivitySelection.defaultIndex(result) : -1);
            }

            @Override
            public void onError(ApiException error) {
                activities.clear();
                adapter.notifyDataSetChanged();
                message.setText(error.getMessage());
                message.setVisibility(View.VISIBLE);
                select(-1);
            }
        });
    }

    private void select(int position) {
        Models.RoomActivity activity = position >= 0 && position < activities.size() ? activities.get(position) : null;
        selected = ActivitySelection.canStart(activity) ? position : -1;
        adapter.setSelected(selected);
        startButton.setEnabled(selected >= 0);
        startButton.setText(selected >= 0 && activities.get(selected).isCallOpen()
                ? R.string.choice_resume : R.string.choice_start);
        if (activity != null && activity.isCallClosed()) toast(getString(R.string.choice_already_closed));
    }

    private void confirmStart() {
        if (selected < 0) return;
        final Models.RoomActivity activity = activities.get(selected);
        String hours = Times.range(activity.startsAt, activity.endsAt, TimeZone.getDefault());
        new AlertDialog.Builder(this)
                .setTitle(activity.isCallOpen() ? R.string.choice_resume : R.string.choice_start)
                .setMessage(getString(R.string.choice_confirm, activity.nom, hours))
                .setNegativeButton(R.string.cancel, null)
                .setPositiveButton(activity.isCallOpen() ? R.string.resume_short : R.string.start_short,
                        new DialogInterface.OnClickListener() {
                            @Override
                            public void onClick(DialogInterface dialog, int which) {
                                if (activity.needsBadgeToStart()) {
                                    badge.show(getString(R.string.badge_reason_open), new BadgePrompt.Callback() {
                                        @Override
                                        public void onBadge(String cardId) {
                                            start(activity, cardId);
                                        }
                                    });
                                } else {
                                    start(activity, null);
                                }
                            }
                        })
                .show();
    }

    private void start(final Models.RoomActivity activity, final String supervisorCard) {
        startButton.setEnabled(false);
        final ApiClient api = config.api();
        runAsync(new Task<Models.SessionState>() {
            @Override
            public Models.SessionState run() throws ApiException {
                return api.startSession(activity.id, supervisorCard); // idempotent : reprend l'appel ouvert s'il existe
            }
        }, new Callback<Models.SessionState>() {
            @Override
            public void onSuccess(Models.SessionState session) {
                startActivity(RollCallActivity.intent(ActivityChoiceActivity.this, session.id));
            }

            @Override
            public void onError(ApiException error) {
                startButton.setEnabled(true);
                showError(getString(R.string.start_failed), error.getMessage());
                load();
            }
        });
    }

    /** Ligne de liste : horaire en grand, nom, état de l'appel. */
    private static final class ActivityAdapter extends BaseAdapter {
        private final List<Models.RoomActivity> items;
        private final LayoutInflater inflater;
        private final Context context;
        private int selected = -1;

        ActivityAdapter(Context context, List<Models.RoomActivity> items) {
            this.context = context;
            this.items = items;
            this.inflater = LayoutInflater.from(context);
        }

        void setSelected(int position) {
            selected = position;
            notifyDataSetChanged();
        }

        @Override
        public int getCount() {
            return items.size();
        }

        @Override
        public Object getItem(int position) {
            return items.get(position);
        }

        @Override
        public long getItemId(int position) {
            return items.get(position).id;
        }

        @Override
        public View getView(int position, View convertView, ViewGroup parent) {
            View row = convertView != null ? convertView : inflater.inflate(R.layout.item_activity, parent, false);
            Models.RoomActivity a = items.get(position);
            ((TextView) row.findViewById(R.id.item_hours)).setText(Times.range(a.startsAt, a.endsAt, TimeZone.getDefault()));
            ((TextView) row.findViewById(R.id.item_name)).setText(a.nom);
            TextView badge = (TextView) row.findViewById(R.id.item_badge);
            if (a.isCallClosed()) {
                badge.setText(R.string.badge_closed);
            } else if (a.isCallOpen()) {
                badge.setText(R.string.badge_open);
            } else if (a.suggested) {
                badge.setText(R.string.badge_suggested);
            } else {
                badge.setText("");
            }
            badge.setVisibility(badge.getText().length() == 0 ? View.GONE : View.VISIBLE);
            row.setAlpha(a.isCallClosed() ? 0.45f : 1f);
            row.setBackgroundColor(position == selected ? context.getColor(R.color.selected_row) : Color.TRANSPARENT);
            return row;
        }
    }
}
