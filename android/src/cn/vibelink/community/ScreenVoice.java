package cn.vibelink.community;

import android.Manifest;
import android.app.AlertDialog;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.media.AudioRecord;
import android.os.*;
import android.view.*;
import android.widget.*;
import java.io.*;
import java.util.*;
import java.util.concurrent.*;
import org.json.JSONObject;

final class ScreenVoice {
  private final Screen view;
  private final Link link;
  private final SharedPreferences prefs;
  private final TextView button;
  private final ExecutorService audio = Executors.newSingleThreadExecutor();
  private final ExecutorService commands = Executors.newSingleThreadExecutor();
  private volatile int session;
  private volatile boolean holding;
  private volatile boolean sending;
  private int mode;
  private String wake;
  private volatile long awakeUntil;

  ScreenVoice(Screen view, Link link, TextView button) {
    this.view = view;
    this.link = link;
    this.button = button;
    prefs = view.getSharedPreferences("bridge", 0);
    button.setOnClickListener(v -> {
      if (mode == 0) choose();
      else stop();
    });
    button.setOnTouchListener((v, e) -> {
      if (mode != 1) return false;
      int event = e.getActionMasked();
      if (event == MotionEvent.ACTION_DOWN && !sending && !holding) {
        holding = true;
        button.setText("松开发送 · 上滑取消");
        listen(1);
      } else if (holding && (event == MotionEvent.ACTION_CANCEL || e.getY() < -view.dp(32))) {
        session++;
        holding = false;
        sending = false;
        button.setText("按住说话");
      } else if (event == MotionEvent.ACTION_UP) {
        holding = false;
      }
      return true;
    });
  }

  void choose() {
    stop();
    if (Build.VERSION.SDK_INT >= 23 &&
        view.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
      view.requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, 30);
      return;
    }
    EditText editor = new EditText(view);
    editor.setSingleLine(true);
    editor.setText(prefs.getString("wake", "小声桥"));
    editor.setHint("自定义唤醒词");
    LinearLayout box = new LinearLayout(view);
    box.setOrientation(LinearLayout.VERTICAL);
    box.setPadding(view.dp(18), 0, view.dp(18), 0);
    RadioGroup choices = new RadioGroup(view);
    String[] names = {"按住说话", "唤醒词 + 指令", "连续对话 · 停顿后发送"};
    for (int i = 0; i < names.length; i++) {
      RadioButton item = new RadioButton(view);
      item.setText(names[i]);
      item.setId(i + 1);
      choices.addView(item);
    }
    choices.check(1);
    box.addView(choices);
    box.addView(editor);
    new AlertDialog.Builder(view).setTitle("启用 SayHand 语音操作")
        .setMessage("指令会交给模型查看屏幕并操作电脑，可能产生费用。免按模式将语音片段传到电脑识别，切到后台或小窗时停止监听。")
        .setView(box).setNegativeButton("仅观看", null)
        .setPositiveButton("启用", (dialog, which) -> {
          wake = editor.getText().toString().trim();
          if (normalized(wake).isEmpty()) wake = "小声桥";
          prefs.edit().putString("wake", wake).apply();
          mode = choices.getCheckedRadioButtonId();
          if (mode == 1) button.setText("按住说话");
          else listen(mode);
        }).show();
  }

  private static String normalized(String text) {
    return text.replaceAll("[\\s\\p{P}]+", "").toLowerCase(Locale.ROOT);
  }

  private String command(String text) {
    if (SystemClock.elapsedRealtime() < awakeUntil) {
      awakeUntil = 0;
      return text;
    }
    String key = normalized(wake);
    for (int i = 1; i <= text.length(); i++) {
      String prefix = normalized(text.substring(0, i));
      if (prefix.equals(key)) {
        String rest = text.substring(i).replaceFirst("^[\\s\\p{P}]+", "");
        if (rest.isEmpty()) awakeUntil = SystemClock.elapsedRealtime() + 10000;
        return rest;
      }
      if (prefix.length() >= key.length()) break;
    }
    return "";
  }

  private void prompt(int ticket, String message) {
    view.runOnUiThread(() -> {
      if (session == ticket) button.setText(message);
    });
  }

  // Keep a short pre-roll and end a phrase after 850 ms of quiet.
  private byte[] capture(AudioRecord mic, int ticket, boolean manual) throws IOException {
    int rate = mic.getSampleRate();
    byte[] buf = new byte[rate / 10];
    ByteArrayOutputStream out = new ByteArrayOutputStream();
    int quiet = 0, voiced = 0;
    while (ticket == session && (!manual || holding) && out.size() < rate * 90) {
      int n = mic.read(buf, 0, buf.length);
      if (n <= 0) throw new IOException("录音中断");
      if (manual) {
        out.write(buf, 0, n);
        continue;
      }
      if (Tasks.speaking()) {
        out.reset();
        voiced = quiet = 0;
        continue;
      }
      long energy = 0;
      for (int i = 0; i + 1 < n; i += 2) {
        int sample = (short)((buf[i] & 255) | (buf[i + 1] << 8));
        energy += (long)sample * sample;
      }
      if (energy > 320L * 320 * n / 2) {
        quiet = 0;
        voiced += n;
      } else quiet += n;
      if (voiced == 0 && out.size() > rate / 2) out.reset();
      out.write(buf, 0, n);
      if (quiet >= rate * 17 / 10) {
        if (voiced >= rate / 4) break;
        out.reset();
        voiced = quiet = 0;
      }
    }
    return out.toByteArray();
  }

  private void listen(int selected) {
    int ticket = ++session;
    audio.execute(() -> {
      boolean manual = selected == 1;
      while (session == ticket) {
        try {
          if (!manual) prompt(ticket, selected == 3 ? "连续听写 · 点此关闭"
              : SystemClock.elapsedRealtime() < awakeUntil ? "已唤醒，请说指令" : "说「" + wake + "」 · 点此关闭");
          AudioRecord rec = Main.microphone();
          byte[] pcm;
          int rate = rec.getSampleRate();
          try {
            pcm = capture(rec, ticket, manual);
          } finally {
            rec.release();
          }
          if (ticket != session) return;
          if (pcm.length < rate * 2 / 5) throw new IOException("请按住说话再松手");
          sending = true;
          prompt(ticket, "识别中…");
          boolean cloud = selected != 2 && prefs.getBoolean("cloudSpeech", false);
          String text = link.send("voice?rate=" + rate + (cloud ? "&asr=sayhand" : ""), pcm).getString("text").trim();
          if (ticket != session) return;
          if (selected == 2) text = command(text);
          if (ticket != session) return;
          if (!text.isEmpty()) {
            if (!manual && normalized(text).matches("确认.*|我确认.*|好的确认.*")) {
              view.runOnUiThread(() -> view.tip("请核对画面后手动确认"));
            } else {
              prompt(ticket, "正在发送…");
              send("send", text, !manual);
            }
          }
        } catch (Exception e) {
          if (ticket != session) return;
          if (!manual && ("没听清，请再说一遍".equals(e.getMessage()) ||
              "声音太轻，请靠近麦克风".equals(e.getMessage()))) continue;
          view.runOnUiThread(() -> {
            if (ticket == session) {
              view.tip(e.getMessage() == null ? "语音连接失败" : e.getMessage());
              if (!manual) stop();
            }
          });
          return;
        } finally {
          if (session == ticket) {
            sending = false;
            if (manual) {
              holding = false;
              prompt(ticket, "按住说话");
            }
          }
        }
        if (manual) return;
      }
    });
  }

  private void send(String op, String text, boolean handsfree) throws Exception {
    JSONObject body = new JSONObject().put("op", op).put("to", "@sayhand")
        .put("text", text).put("handsfree", handsfree).put("execute", true).put("nonce", UUID.randomUUID().toString());
    link.post("action", body);
    view.runOnUiThread(() -> {
      Tasks.remember(view, "我 → SayHand", text);
      if (!view.isDestroyed()) view.tip("已送达 · " + text);
    });
  }

  void control(boolean resume) {
    if (!resume) stop();
    commands.execute(() -> {
      try {
        send(resume ? "resume" : "stop", resume ? "继续" : "停止", false);
      } catch (Exception e) {
        view.runOnUiThread(() -> view.tip(e.getMessage()));
      }
    });
  }

  void stop() {
    session++;
    mode = 0;
    awakeUntil = 0;
    holding = sending = false;
    button.setText("启用语音");
  }

  void close() {
    stop();
    audio.shutdownNow();
    commands.shutdownNow();
  }
}
