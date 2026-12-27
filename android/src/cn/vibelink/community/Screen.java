package cn.vibelink.community;

import android.app.*;
import android.content.pm.PackageManager;
import android.util.Rational;
import android.content.SharedPreferences;
import android.graphics.*;
import android.os.*;
import android.util.Base64;
import android.view.*;
import android.widget.*;
import java.io.IOException;
import java.util.concurrent.*;
import org.json.JSONObject;

/** Touch gestures stay local. Voice is enabled only for the current viewing session. */
public final class Screen extends Activity {
  private final Handler ui = new Handler(Looper.getMainLooper());
  private final ExecutorService worker = Executors.newSingleThreadExecutor();
  private final Runnable next = this::request;
  private Link link;
  private Picture picture;
  private TextView status, selector, notice;
  private int monitor = 1, count = 1;
  private String last = "";

  private ScreenVoice voice;
  private SharedPreferences prefs;
  private LinearLayout bar, controls;
  private TextView resume, halt;
  private boolean follow = true, small;
  private JSONObject hand;
  private int still;
  private String quality;

  int dp(int n) {
    return Math.round(n * getResources().getDisplayMetrics().density);
  }

  private TextView label(String title, int color) {
    TextView t = new TextView(this);
    t.setText(title);
    t.setGravity(Gravity.CENTER);
    t.setTextSize(14);
    t.setTextColor(color);
    t.setPadding(dp(12), 0, dp(12), 0);
    return t;
  }

  @Override
  protected void onCreate(Bundle state) {
    super.onCreate(state);
    prefs = getSharedPreferences("bridge", 0);
    quality = prefs.getString("quality", "高清");
    follow = prefs.getBoolean("follow", true);
    try {
      link = new Link(prefs.getString("host", ""), prefs.getString("pin", ""),
          prefs.getString("token", ""));
    } catch (Exception e) {
      Toast.makeText(this, "请先连接电脑", Toast.LENGTH_SHORT).show();
      finish();
      return;
    }
    getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON
        | WindowManager.LayoutParams.FLAG_SECURE);
    getWindow().setStatusBarColor(Main.INK);
    getWindow().setNavigationBarColor(Color.BLACK);
    LinearLayout root = new LinearLayout(this);
    root.setOrientation(LinearLayout.VERTICAL);
    root.setBackgroundColor(Color.BLACK);
    Main.insets(root);
    bar = new LinearLayout(this);
    bar.setBackgroundColor(Main.INK);
    status = label("连接中", Main.LIME);
    status.setSingleLine();
    status.setEllipsize(android.text.TextUtils.TruncateAt.END);
    status.setOnClickListener(v -> progress());
    status.setGravity(Gravity.CENTER_VERTICAL);
    bar.addView(status, new LinearLayout.LayoutParams(0, -1, 1));
    selector = label("", Color.WHITE);
    selector.setVisibility(View.GONE);
    selector.setOnClickListener(v -> {
      follow = false;
      monitor = monitor % count + 1;
      last = "";
      picture.clear();
      selector.setText("切换中…");
      selector.setEnabled(false);
      notice.setText("正在切换屏幕");
    });
    bar.addView(selector, -2, -1);
    TextView options = label("设置", Color.WHITE);
    options.setOnClickListener(v -> settings());
    bar.addView(options, -2, -1);
    TextView close = label("关闭", Main.LIME);
    close.setOnClickListener(v -> finish());
    bar.addView(close, -2, -1);
    root.addView(bar, -1, dp(50));
    FrameLayout canvas = new FrameLayout(this);
    picture = new Picture();
    canvas.addView(picture, -1, -1);
    notice = label("正在获取电脑画面…", Color.WHITE);
    canvas.addView(notice, -1, -1);
    root.addView(canvas, new LinearLayout.LayoutParams(-1, 0, 1));
    controls = new LinearLayout(this);
    controls.setBackgroundColor(Main.INK);
    TextView talk = label("启用语音", Main.INK);
    talk.setBackgroundColor(Main.LIME);
    voice = new ScreenVoice(this, link, talk);
    controls.addView(talk, new LinearLayout.LayoutParams(0, -1, 1));
    resume = label("继续", Main.LIME);
    resume.setVisibility(View.GONE);
    resume.setOnClickListener(v -> {
      resume.setEnabled(false);
      voice.control(true);
    });
    controls.addView(resume, -2, -1);
    halt = label("停止", Main.WARM);
    halt.setVisibility(View.GONE);
    halt.setOnClickListener(v -> voice.control(false));
    controls.addView(halt, -2, -1);
    if (Build.VERSION.SDK_INT >= 26 && getPackageManager().hasSystemFeature(PackageManager.FEATURE_PICTURE_IN_PICTURE)) {
      TextView pip = label("小窗", Color.WHITE);
      pip.setOnClickListener(v -> {
        voice.stop();
        boolean entering;
        try {
          entering = enterPictureInPictureMode(new PictureInPictureParams.Builder()
              .setAspectRatio(new Rational(16, 9)).build());
        } catch (IllegalStateException | SecurityException e) {
          entering = false;
        }
        if (!entering) tip("请在系统设置中允许声桥使用画中画");
      });
      controls.addView(pip, -2, -1);
    }
    root.addView(controls, -1, dp(50));
    setContentView(root);
    ui.post(next);
  }

  void tip(String text) {
    Toast.makeText(this, text, Toast.LENGTH_SHORT).show();
  }

  private void progress() {
    if (hand == null) return;
    StringBuilder s = new StringBuilder();
    org.json.JSONArray items = hand.optJSONArray("log");
    if (items != null) for (int i = 0; i < items.length(); i++) {
      s.append(items.optJSONObject(i).optString("text")).append("\n");
    }
    new AlertDialog.Builder(this).setTitle(hand.optString("status")).setMessage(s)
        .setPositiveButton("关闭", null).show();
  }

  private void settings() {
    String[] labels = {"画质 · " + quality, "自动跟随 SayHand 屏幕", "光标高亮", "自动放大操作区域", "省流量", "语音模式与唤醒词", "查看操作进度"};
    String[] keys = {"", "follow", "cursor", "zoom", "saveData"};
    boolean[] flags = {false, follow, prefs.getBoolean("cursor", true),
        prefs.getBoolean("zoom", false), prefs.getBoolean("saveData", false)};
    for (int i = 1; i <= 4; i++) labels[i] += flags[i] ? "   ✓" : "";
    new AlertDialog.Builder(this).setTitle("查看电脑").setItems(labels, (d, i) -> {
      if (i == 0) {
        String[] modes = {"流畅", "高清", "原画"};
        new AlertDialog.Builder(this).setTitle("画质").setItems(modes, (dlg, q) -> {
          quality = modes[q];
          prefs.edit().putString("quality", quality).apply();
          last = "";
        }).show();
      } else if (i == 5) voice.choose();
      else if (i == 6) progress();
      else {
        prefs.edit().putBoolean(keys[i], !flags[i]).apply();
        if (i == 1) follow = !follow;
        if (i == 3) picture.resetZoom();
        tip(labels[i].replace("   ✓", "") + (flags[i] ? "已关闭" : "已开启"));
      }
    }).show();
  }

  @Override public void onRequestPermissionsResult(int request, String[] permissions, int[] results) {
    if (request == 30 && results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED)
      voice.choose();
    else tip("语音需要麦克风权限");
  }

  @Override public void onPictureInPictureModeChanged(boolean enabled, android.content.res.Configuration config) {
    super.onPictureInPictureModeChanged(enabled, config);
    small = enabled;
    bar.setVisibility(small ? View.GONE : View.VISIBLE);
    controls.setVisibility(small ? View.GONE : View.VISIBLE);
    if (small) voice.stop();
  }

  private void request() {
    if (isFinishing() || worker.isShutdown()) return;
    int screen = monitor;
    String rev = last;
    boolean auto = follow;
    boolean economize = prefs.getBoolean("saveData", false) || small;
    String mode = economize ? "流畅" : quality;
    worker.execute(() -> {
      try {
        JSONObject r = link.post("screen", new JSONObject().put("monitor", screen)
            .put("quality", mode).put("follow", auto).put("last", rev));
        if (r.optBoolean("blocked")) {
          ui.post(() -> {
            if (isFinishing()) return;
            Toast.makeText(this, "电脑端已关闭「允许手机看屏」", Toast.LENGTH_LONG).show();
            finish();
          });
          return;
        }
        byte[] data = r.has("jpeg") ? Base64.decode(r.getString("jpeg"), Base64.DEFAULT) : null;
        Bitmap frame = data == null ? null : BitmapFactory.decodeByteArray(data, 0, data.length);
        if (frame == null && (rev.isEmpty() || !rev.equals(r.getString("rev"))))
          throw new IOException("无法读取画面");
        ui.post(() -> {
          if (isFinishing() || worker.isShutdown()) return;
          if (screen != monitor || auto != follow) {
            ui.post(next);
            return;
          }
          hand = r.optJSONObject("sayhand");
          Tasks.observe(this, r);
          boolean active = hand != null && hand.optBoolean("running");
          resume.setVisibility(active && hand.optBoolean("paused") ? View.VISIBLE : View.GONE);
          resume.setEnabled(true);
          halt.setVisibility(active ? View.VISIBLE : View.GONE);
          monitor = r.optInt("monitor", screen);
          if (monitor != screen) picture.resetZoom();
          if (frame != null) picture.show(frame);
          picture.pointer(r.optJSONArray("cursor"), r.optBoolean("target"));
          still = frame == null ? Math.min(6, still + 1) : 0;
          last = r.optString("rev");
          count = r.optInt("count", 1);
          selector.setVisibility(count > 1 ? View.VISIBLE : View.GONE);
          selector.setEnabled(true);
          selector.setText((follow ? "跟随 " : "切屏 ") + monitor + "/" + count);
          notice.setText("");
          status.setText(active ? hand.optString("status") + "  ›" : "●  电脑画面");
          int delay = economize ? 1000 + still * 500 : (link.remote ? 450 : 180) + still * 80;
          ui.postDelayed(next, delay);
        });
      } catch (Exception e) {
        ui.post(() -> {
          if (isFinishing() || worker.isShutdown()) return;
          last = "";
          picture.clear();
          selector.setEnabled(true);
          if (screen > 1) {
            monitor = 1;
            follow = false;
          }
          status.setText("画面中断");
          notice.setText(e.getMessage() + "\n正在重试…");
          ui.postDelayed(next, 2000);
        });
      }
    });
  }

  @Override protected void onPause() {
    if (voice != null) voice.stop();
    super.onPause();
  }

  @Override protected void onStop() {
    ui.removeCallbacksAndMessages(null);
    worker.shutdownNow();
    if (voice != null) voice.close();
    if (picture != null) picture.clear();
    if (!isFinishing()) finish();
    super.onStop();
  }

  // Scaling and dragging affect only this canvas, never the remote pointer.
  private final class Picture extends View {
    private final Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG);
    private final RectF bounds = new RectF();
    private Bitmap image;
    private final Paint marker = new Paint(Paint.ANTI_ALIAS_FLAG);
    private float px = -1, py;
    private boolean tracking;

    void resetZoom() {
      tracking = false;
      zoom = 1;
      x = y = 0;
      invalidate();
    }

    void pointer(org.json.JSONArray cursor, boolean target) {
      px = cursor == null ? -1 : (float)cursor.optDouble(0);
      py = cursor == null ? -1 : (float)cursor.optDouble(1);
      if (target && px >= 0 && prefs.getBoolean("zoom", false)) {
        tracking = true;
        zoom = 2.2f;
      } else if (tracking) resetZoom();
      invalidate();
    }
    private float zoom = 1, x, y, previousX, previousY;
    private final ScaleGestureDetector pinch;

    Picture() {
      super(Screen.this);
      pinch = new ScaleGestureDetector(Screen.this, new ScaleGestureDetector.SimpleOnScaleGestureListener() {
        @Override public boolean onScale(ScaleGestureDetector g) {
          float old = zoom;
          zoom = Math.max(1, Math.min(5, zoom * g.getScaleFactor()));
          x += (g.getFocusX() - getWidth() / 2f - x) * (1 - zoom / old);
          y += (g.getFocusY() - getHeight() / 2f - y) * (1 - zoom / old);
          invalidate();
          return true;
        }
      });
    }

    void show(Bitmap frame) {
      image = frame;
      invalidate();
    }

    void clear() {
      zoom = 1;
      x = y = 0;
      show(null);
    }

    @Override public boolean onTouchEvent(MotionEvent event) {
      tracking = false;
      pinch.onTouchEvent(event);
      if (event.getActionMasked() == MotionEvent.ACTION_MOVE && event.getPointerCount() == 1) {
        x += event.getX() - previousX;
        y += event.getY() - previousY;
        invalidate();
      }
      int index = event.getActionMasked() == MotionEvent.ACTION_POINTER_UP && event.getActionIndex() == 0 ? 1 : 0;
      previousX = event.getX(index);
      previousY = event.getY(index);
      return true;
    }

    @Override protected void onDraw(Canvas canvas) {
      if (image == null) return;
      float scale = zoom * Math.min((float) getWidth() / image.getWidth(), (float) getHeight() / image.getHeight());
      float w = image.getWidth() * scale, h = image.getHeight() * scale;
      float dx = Math.max(0, (w - getWidth()) / 2f), dy = Math.max(0, (h - getHeight()) / 2f);
      if (tracking) {
        x = (0.5f - px) * w;
        y = (0.5f - py) * h;
      }
      x = Math.max(-dx, Math.min(dx, x));
      y = Math.max(-dy, Math.min(dy, y));
      bounds.set(0, 0, w, h);
      bounds.offset((getWidth() - w) / 2f + x, (getHeight() - h) / 2f + y);
      canvas.drawBitmap(image, null, bounds, paint);
      if (px >= 0 && prefs.getBoolean("cursor", true)) {
        float cx = bounds.left + px * w, cy = bounds.top + py * h;
        marker.setStyle(Paint.Style.FILL);
        marker.setColor(0x44ffbf23);
        canvas.drawCircle(cx, cy, dp(12), marker);
        marker.setStyle(Paint.Style.STROKE);
        marker.setStrokeWidth(dp(2));
        marker.setColor(0xffffb300);
        canvas.drawCircle(cx, cy, dp(12), marker);
      }
    }
  }
}
