package cn.vibelink.community;

import android.app.*;
import android.content.*;
import android.os.*;
import java.util.concurrent.*;
import org.json.JSONObject;

public final class TaskWatch extends Service {
  static boolean running;
  private final Handler main = new Handler(Looper.getMainLooper());
  private final ScheduledExecutorService timer = Executors.newSingleThreadScheduledExecutor();

  @Override public IBinder onBind(Intent intent) { return null; }

  @Override public int onStartCommand(Intent intent, int flags, int id) {
    if (intent != null && "stop".equals(intent.getAction())) {
      stopSelf();
      return START_NOT_STICKY;
    }
    if (running) return START_NOT_STICKY;
    Intent stop = new Intent(this, TaskWatch.class).setAction("stop");
    PendingIntent action = PendingIntent.getService(this, 1, stop, PendingIntent.FLAG_IMMUTABLE);
    startForeground(1, Tasks.notification(this, true).setContentTitle("声桥 · 正在接收任务提醒")
        .addAction(android.R.drawable.ic_delete, "停止", action).setOngoing(true).build());
    running = true;
    SharedPreferences p = getSharedPreferences("bridge", 0);
    timer.scheduleWithFixedDelay(() -> {
      if (!p.contains("token")) {
        stopSelf();
        return;
      }
      try {
        Link link = new Link(p.getString("host", ""), p.getString("pin", ""), p.getString("token", ""));
        JSONObject data = link.send("alerts", new byte[0]);
        main.post(() -> { if (running) Tasks.observe(this, data); });
      } catch (Exception offline) {
        // Retry on the next interval.
      }
    }, 1, 5, TimeUnit.SECONDS);
    main.postDelayed(() -> stopSelf(), 3600000L);
    return START_NOT_STICKY;
  }

  @Override public void onTimeout(int startId, int type) { stopSelf(); }

  @Override public void onDestroy() {
    running = false;
    timer.shutdownNow();
    main.removeCallbacksAndMessages(null);
    stopForeground(true);
    super.onDestroy();
  }
}
