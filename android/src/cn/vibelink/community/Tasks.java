package cn.vibelink.community;

import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.os.*;
import android.speech.tts.TextToSpeech;
import android.widget.*;
import java.text.DateFormat;
import java.util.*;
import org.json.*;

final class Tasks {
  static final int PERMISSION = 61;
  private static TextToSpeech speaker;
  private static boolean ready;
  private static String pending;
  private static long quietUntil;

  static boolean speaking() {
    return SystemClock.elapsedRealtime() < quietUntil || speaker != null && speaker.isSpeaking();
  }

  static void remember(Context c, String who, String text) {
    if (text.trim().isEmpty()) return;
    SharedPreferences prefs = c.getSharedPreferences("bridge", 0);
    String time = DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT).format(new Date());
    String entries = time + "   " + who + "\n" + text + "\n\n" + prefs.getString("history", "");
    prefs.edit().putString("history", entries.substring(0, Math.min(entries.length(), 60000))).apply();
  }

  static void history(Main m) {
    TextView view = m.txt(m.prefs.getString("history", "还没有对话"), 15, Main.INK, false);
    view.setTextIsSelectable(true);
    m.pad(view, 20, 14);
    ScrollView scroll = new ScrollView(m);
    scroll.addView(view);
    new AlertDialog.Builder(m).setTitle("最近对话 · 仅本机").setView(scroll)
        .setPositiveButton("关闭", null)
        .setNeutralButton("清空", (d, i) -> m.confirm("清空对话历史？", "删除手机保存的最近对话。", "清空",
            () -> m.prefs.edit().remove("history").apply())).show();
  }

  static void commands(Main m) {
    EditText editor = new EditText(m);
    editor.setText(m.prefs.getString("commands", ""));
    editor.setHint("每行一条，名称=指令\n打开项目=打开 SolidWorks，加载最近的项目");
    editor.setMinLines(4);
    AlertDialog dialog = new AlertDialog.Builder(m).setTitle("SayHand 快捷指令").setView(editor)
        .setPositiveButton("保存", null).setNegativeButton("取消", null).show();
    dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
      String text = editor.getText().toString().trim();
      if (!text.isEmpty()) {
        for (String line : text.split("\n")) {
          String[] parts = line.split("=", 2);
          if (parts.length < 2 || parts[0].trim().isEmpty() || parts[1].trim().isEmpty()
              || parts[0].length() > 20 || parts[1].length() > 2000) {
            editor.setError("每行填写名称=指令，名称最多 20 字，指令最多 2000 字");
            return;
          }
        }
      }
      m.prefs.edit().putString("commands", text).apply();
      m.shortcuts();
      dialog.dismiss();
    });
  }

  static void settings(Main m) {
    String[] labels = {"任务通知与振动", "朗读结果和提醒", "后台接收提醒（本次最多 1 小时）"};
    boolean[] enabled = {m.prefs.getBoolean("notify", false), m.prefs.getBoolean("speak", false), TaskWatch.running || m.prefs.getBoolean("pendingWatch", false)};
    m.prefs.edit().remove("pendingWatch").apply();
    new AlertDialog.Builder(m).setTitle("任务提醒").setMultiChoiceItems(labels, enabled,
        (d, i, on) -> enabled[i] = on).setPositiveButton("保存", (d, i) -> {
          boolean notify = enabled[0] || enabled[2];
          m.prefs.edit().putBoolean("notify", notify).putBoolean("speak", enabled[1]).apply();
          if (!enabled[1] && speaker != null) {
            speaker.stop();
            speaker.shutdown();
            speaker = null;
            ready = false;
            pending = null;
          }
          if (notify && Build.VERSION.SDK_INT >= 33 &&
              m.checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            m.prefs.edit().putBoolean("pendingWatch", enabled[2]).apply();
            m.requestPermissions(new String[]{android.Manifest.permission.POST_NOTIFICATIONS}, PERMISSION);
            return;
          }
          Intent watch = new Intent(m, TaskWatch.class);
          if (enabled[2]) {
            if (Build.VERSION.SDK_INT >= 26) m.startForegroundService(watch);
            else m.startService(watch);
          } else m.stopService(watch);
        }).setNegativeButton("取消", null).show();
  }

  static void observe(Context c, JSONObject data) {
    JSONObject hand = data.optJSONObject("sayhand");
    if (hand != null) signal(c, "SayHand", hand.optJSONObject("signal"));
    JSONObject alerts = data.optJSONObject("alerts");
    if (alerts == null) return;
    Iterator<String> it = alerts.keys();
    while (it.hasNext()) {
      String key = it.next();
      signal(c, "gpt".equals(key) ? "Codex" : "ds".equals(key) ? "DeepSeek" : key, alerts.optJSONObject(key));
    }
  }

  private static void signal(Context c, String name, JSONObject event) {
    if (event == null) return;
    SharedPreferences p = c.getSharedPreferences("bridge", 0);
    String id = name + "/" + event.optString("id");
    Set<String> seen = new HashSet<>(p.getStringSet("events", Collections.emptySet()));
    if (!seen.add(id)) return;
    if (seen.size() > 250) {
      seen.clear();
      seen.add(id);
    }
    p.edit().putStringSet("events", seen).apply();
    String text = event.optString("text", "任务状态已更新");
    remember(c, name, text);
    String kind = event.optString("kind");
    String title = name + ("done".equals(kind) ? " 已完成" : "error".equals(kind) ? " 出错"
        : "confirm".equals(kind) ? " 等待确认" : "pause".equals(kind) ? " 已暂停" : " 已结束");
    if (p.getBoolean("notify", false)) {
      NotificationManager nm = (NotificationManager)c.getSystemService(Context.NOTIFICATION_SERVICE);
      Notification.Builder b = notification(c, false).setContentTitle(title).setContentText(text)
          .setAutoCancel(true).setStyle(new Notification.BigTextStyle().bigText(text));
      if (Build.VERSION.SDK_INT < 26) b.setDefaults(Notification.DEFAULT_VIBRATE);
      try {
        nm.notify(100 + (name.hashCode() & 65535), b.build());
      } catch (SecurityException denied) {
        p.edit().putBoolean("notify", false).apply();
      }
    }
    if (p.getBoolean("speak", false)) speak(c, title + "。" + text.substring(0, Math.min(500, text.length())));
  }

  static Notification.Builder notification(Context c, boolean monitor) {
    String channel = monitor ? "monitor" : "tasks";
    Notification.Builder b;
    if (Build.VERSION.SDK_INT >= 26) {
      NotificationManager nm = (NotificationManager)c.getSystemService(Context.NOTIFICATION_SERVICE);
      NotificationChannel ch = new NotificationChannel(channel, monitor ? "后台连接" : "任务提醒",
          monitor ? NotificationManager.IMPORTANCE_LOW : NotificationManager.IMPORTANCE_DEFAULT);
      ch.enableVibration(!monitor);
      nm.createNotificationChannel(ch);
      b = new Notification.Builder(c, channel);
    } else b = new Notification.Builder(c);
    Intent open = new Intent(c, Main.class).addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
    return b.setSmallIcon(android.R.drawable.stat_notify_chat).setVisibility(Notification.VISIBILITY_PRIVATE)
        .setContentIntent(PendingIntent.getActivity(c, 0, open, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
  }

  private static void speak(Context c, String message) {
    pending = message;
    quietUntil = SystemClock.elapsedRealtime() + 1500;
    if (speaker == null) {
      Context app = c.getApplicationContext();
      speaker = new TextToSpeech(app, status -> {
        if (speaker == null) return;
        ready = status == TextToSpeech.SUCCESS && speaker.setLanguage(Locale.CHINESE) >= 0;
        if (ready && pending != null) speak(app, pending);
        else Toast.makeText(app, "请在系统语音合成设置中安装中文语音", Toast.LENGTH_LONG).show();
      });
    } else if (ready) {
      speaker.speak(pending, TextToSpeech.QUEUE_ADD, null, UUID.randomUUID().toString());
      pending = null;
    }
  }
}
