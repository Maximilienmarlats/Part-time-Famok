package fr.epitech.famoco.presence.ui;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.DialogInterface;
import android.content.Intent;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.view.WindowManager;
import android.widget.EditText;
import android.widget.Toast;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import fr.epitech.famoco.presence.Config;
import fr.epitech.famoco.presence.R;
import fr.epitech.famoco.presence.api.ApiException;
import fr.epitech.famoco.presence.logic.PinGuard;

/** Base des écrans : un thread réseau par écran, retours sur le thread UI uniquement si l'écran existe encore. */
public abstract class BaseActivity extends Activity {

    /** Travail réseau exécuté hors du thread UI. */
    protected interface Task<T> {
        T run() throws ApiException;
    }

    /** Réception du résultat sur le thread UI. */
    protected interface Callback<T> {
        void onSuccess(T result);

        void onError(ApiException error);
    }

    protected final Handler ui = new Handler(Looper.getMainLooper());
    private ExecutorService network;
    private boolean destroyed;
    protected Config config;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        network = Executors.newSingleThreadExecutor(); // un seul thread : les requêtes partent dans l'ordre
        config = Config.load(this);
    }

    @Override
    protected void onDestroy() {
        destroyed = true;
        network.shutdownNow();
        super.onDestroy();
    }

    protected <T> void runAsync(final Task<T> task, final Callback<T> callback) {
        network.execute(new Runnable() {
            @Override
            public void run() {
                try {
                    final T result = task.run();
                    post(new Runnable() {
                        @Override
                        public void run() {
                            callback.onSuccess(result);
                        }
                    });
                } catch (final ApiException error) {
                    post(new Runnable() {
                        @Override
                        public void run() {
                            callback.onError(error);
                        }
                    });
                }
            }
        });
    }

    private void post(final Runnable action) {
        ui.post(new Runnable() {
            @Override
            public void run() {
                if (!destroyed && !isFinishing()) action.run();
            }
        });
    }

    protected void toast(String message) {
        Toast.makeText(this, message, Toast.LENGTH_LONG).show();
    }

    protected void showError(String title, String message) {
        new AlertDialog.Builder(this).setTitle(title).setMessage(message)
                .setPositiveButton(android.R.string.ok, null).show();
    }

    /** Ouvre les réglages, après saisie du code si un code d'accès est défini. 5 codes faux -> verrou (PinGuard). */
    protected void openSettingsProtected() {
        if (config.adminPin.isEmpty()) {
            startActivity(new Intent(this, SettingsActivity.class));
            return;
        }
        PinGuard guard = Config.pinGuard(this);
        if (guard.isLocked(System.currentTimeMillis())) {
            toast(getString(R.string.pin_locked, guard.remainingMinutes(System.currentTimeMillis())));
            return;
        }
        final EditText input = new EditText(this);
        input.setInputType(InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_VARIATION_PASSWORD);
        new AlertDialog.Builder(this)
                .setTitle(R.string.pin_title)
                .setView(input)
                .setNegativeButton(R.string.cancel, null)
                .setPositiveButton(android.R.string.ok, new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface dialog, int which) {
                        long now = System.currentTimeMillis();
                        if (Config.pinGuard(BaseActivity.this).isLocked(now)) return;
                        if (config.adminPin.equals(input.getText().toString().trim())) {
                            Config.savePinGuard(BaseActivity.this, PinGuard.reset());
                            startActivity(new Intent(BaseActivity.this, SettingsActivity.class));
                            return;
                        }
                        PinGuard next = Config.pinGuard(BaseActivity.this).afterFailure(now);
                        Config.savePinGuard(BaseActivity.this, next);
                        toast(next.isLocked(now) ? getString(R.string.pin_locked, next.remainingMinutes(now))
                                : getString(R.string.pin_wrong_left, next.attemptsLeft()));
                    }
                })
                .show();
    }

    /** Retour à l'écran d'initialisation (recharge terminal + appel en cours). */
    protected void restartFromInit() {
        Intent intent = new Intent(this, InitActivity.class);
        intent.addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_NEW_TASK);
        startActivity(intent);
        finish();
    }
}
