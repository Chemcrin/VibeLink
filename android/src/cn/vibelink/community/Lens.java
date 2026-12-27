package cn.vibelink.community;

import android.app.*;
import android.content.Intent;
import android.graphics.*;
import android.hardware.Camera;
import android.os.*;
import android.view.*;
import android.widget.*;
import com.google.zxing.*;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;
import java.io.*;
import java.util.*;
import java.util.concurrent.*;

@SuppressWarnings("deprecation")
public class Lens extends Activity implements TextureView.SurfaceTextureListener {
  private Camera cam;
  private TextureView texture;
  private TextView caption;
  private boolean scan, shooting;
  private boolean live;
  private volatile Link stream;
  private final Handler timer = new Handler(Looper.getMainLooper());
  private final Runnable tick = () -> broadcast(false);
  private volatile boolean done, decoding;
  private long lastFrame;
  private int angle;
  private final ExecutorService worker = Executors.newSingleThreadExecutor();

  int dp(float d) {
    return Math.round(d * getResources().getDisplayMetrics().density);
  }

  TextView title(String s, int size, int color) {
    TextView t = new TextView(this);
    t.setText(s);
    t.setTextSize(size);
    t.setTextColor(color);
    t.setGravity(Gravity.CENTER);
    return t;
  }

  FrameLayout.LayoutParams box(int w, int h, int g) {
    return new FrameLayout.LayoutParams(w, h, g);
  }

  @Override
  protected void onCreate(Bundle b) {
    super.onCreate(b);
    getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    getWindow().setStatusBarColor(Color.BLACK);
    scan = getIntent().getBooleanExtra("scan", false);
    live = getIntent().getBooleanExtra("live", false);
    FrameLayout root = new FrameLayout(this);
    root.setBackgroundColor(Color.BLACK);
    texture = new TextureView(this);
    texture.setSurfaceTextureListener(this);
    root.addView(texture, box(-1, -1, 17));
    View overlay =
        new View(this) {
          @Override
          public void onDraw(Canvas c) {
            if (!scan) return;
            float x = getWidth() / 2f,
                y = getHeight() / 2f,
                a = .35f * Math.min(getWidth(), getHeight());
            Paint p = new Paint(1);
            p.setColor(0x99000000);
            c.drawRect(0, 0, getWidth(), y - a, p);
            c.drawRect(0, y + a, getWidth(), getHeight(), p);
            c.drawRect(0, y - a, x - a, y + a, p);
            c.drawRect(x + a, y - a, getWidth(), y + a, p);
            p.setColor(Main.LIME);
            p.setStrokeWidth(dp(4));
            p.setStrokeCap(Paint.Cap.ROUND);
            for (int i : new int[] {-1, 1})
              for (int j : new int[] {-1, 1}) {
                c.drawLine(x + i * a, y + j * a, x + i * (a - dp(28)), y + j * a, p);
                c.drawLine(x + i * a, y + j * a, x + i * a, y + j * (a - dp(28)), p);
              }
          }
        };
    root.addView(overlay, box(-1, -1, 17));
    caption = title(scan ? "扫描电脑右侧的配对码" : live ? "正在连接电脑预览…" : "拍下想让 AI 看的画面", 17, Color.WHITE);
    caption.setBackgroundColor(0x99000000);
    root.addView(caption, box(-1, dp(72), 49));
    LinearLayout bar = new LinearLayout(this);
    bar.setBackgroundColor(0xBB000000);
    bar.setGravity(17);
    TextView exit = title(live ? "停止" : "取消", 16, Color.WHITE);
    exit.setOnClickListener(v -> finish());
    bar.addView(exit, new LinearLayout.LayoutParams(0, -1, 1));
    if (live) {
      TextView capture = title("截帧提问", 17, Main.LIME);
      capture.setOnClickListener(v -> broadcast(true));
      bar.addView(capture, new LinearLayout.LayoutParams(0, -1, 2));
    } else if (scan) {
      TextView tip = title("识别后自动配对", 14, Main.LIME);
      bar.addView(tip, new LinearLayout.LayoutParams(0, -1, 2));
    } else {
      View shutter =
          new View(this) {
            @Override
            protected void onDraw(Canvas c) {
              float x = getWidth() / 2f;
              Paint p = new Paint(1);
              p.setColor(Color.WHITE);
              c.drawCircle(x, x, x - dp(7), p);
              p.setStyle(Paint.Style.STROKE);
              p.setStrokeWidth(dp(3));
              c.drawCircle(x, x, x - dp(2), p);
            }
          };
      shutter.setContentDescription("拍照");
      shutter.setOnClickListener(v -> snap());
      bar.addView(shutter, new LinearLayout.LayoutParams(dp(72), dp(72)));
    }
    TextView focus = title("对焦", 16, Color.WHITE);
    focus.setOnClickListener(v -> focus());
    texture.setOnClickListener(v -> focus());
    bar.addView(focus, new LinearLayout.LayoutParams(0, -1, 1));
    root.addView(bar, box(-1, dp(112), 81));
    Main.insets(root);
    setContentView(root);
  }

  void focus() {
    try {
      if (cam != null && !shooting) cam.autoFocus(null);
    } catch (Exception ignored) {
    }
  }

  void broadcast(boolean capture) {
    Link current = stream;
    if (current == null || done || isFinishing()) return;
    if (cam == null || !texture.isAvailable()) {
      if (!capture) timer.postDelayed(tick, 300);
      return;
    }
    int w = Math.max(1, texture.getWidth()), h = Math.max(1, texture.getHeight());
    float scale = Math.min(1f, (capture ? 1200f : 640f) / Math.max(w, h));
    Bitmap frame =
        texture.getBitmap(Math.max(1, (int) (w * scale)), Math.max(1, (int) (h * scale)));
    if (frame == null) {
      if (!capture) timer.postDelayed(tick, 300);
      return;
    }
    if (capture) {
      done = true;
      timer.removeCallbacks(tick);
    }
    worker.execute(
        () -> {
          String message = "●  已投到电脑   ·   无声音";
          try {
            if (current != stream) return;
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            frame.compress(Bitmap.CompressFormat.JPEG, capture ? 90 : 68, buf);
            if (capture) {
              try (FileOutputStream out = openFileOutput("capture.jpg", MODE_PRIVATE)) {
                buf.writeTo(out);
              }
              runOnUiThread(
                  () -> {
                    setResult(RESULT_OK);
                    finish();
                  });
              return;
            }
            current.send("frame", buf.toByteArray());
          } catch (Exception e) {
            message = capture ? "截图失败，请重试" : "连接中断 · 正在重试";
            if (capture) done = false;
          } finally {
            frame.recycle();
          }
          String text = message;
          runOnUiThread(
              () -> {
                if (stream != current || done) return;
                caption.setText(text);
                timer.removeCallbacks(tick);
                timer.postDelayed(tick, 170);
              });
        });
  }

  Camera.Size size(List<Camera.Size> sizes, int limit, double ratio) {
    Camera.Size best = null;
    double score = Double.MAX_VALUE;
    for (Camera.Size s : sizes) {
      double value =
          Math.abs(s.width - limit) / (double) limit
              + 2 * Math.abs(ratio - s.width / (double) s.height);
      if (value < score) {
        best = s;
        score = value;
      }
    }
    return best;
  }

  void open() {
    if (cam != null || !texture.isAvailable() || isFinishing()) return;
    try {
      Camera.CameraInfo info = new Camera.CameraInfo();
      int index = 0;
      for (; index < Camera.getNumberOfCameras(); index++) {
        Camera.getCameraInfo(index, info);
        if (info.facing == Camera.CameraInfo.CAMERA_FACING_BACK) break;
      }
      if (index >= Camera.getNumberOfCameras()) {
        index = 0;
        Camera.getCameraInfo(index, info);
      }
      cam = Camera.open(index);
      int rotation = getWindowManager().getDefaultDisplay().getRotation() * 90;
      boolean front = info.facing == Camera.CameraInfo.CAMERA_FACING_FRONT;
      angle = (info.orientation + (front ? rotation : 360 - rotation)) % 360;
      cam.setDisplayOrientation(front ? (360 - angle) % 360 : angle);
      Camera.Parameters p = cam.getParameters();
      Camera.Size s = size(p.getSupportedPreviewSizes(), 1280, 4d / 3);
      Camera.Size pic = size(p.getSupportedPictureSizes(), 2048, s.width / (double) s.height);
      p.setPictureSize(pic.width, pic.height);
      p.setPreviewSize(s.width, s.height);
      p.setPreviewFormat(ImageFormat.NV21);
      if (p.getSupportedFocusModes() != null
          && p.getSupportedFocusModes().contains(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE))
        p.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE);
      cam.setParameters(p);
      int w = texture.getWidth(), h = texture.getHeight();
      float scale =
          (angle % 180 == 90 ? s.height / (float) s.width : s.width / (float) s.height) * h / w;
      Matrix m = new Matrix();
      m.setScale(Math.max(1, scale), Math.max(1, 1 / scale), w / 2f, h / 2f);
      texture.setTransform(m);
      cam.setPreviewTexture(texture.getSurfaceTexture());
      if (scan)
        cam.setPreviewCallback(
            (buf, c) -> {
              long now = SystemClock.elapsedRealtime();
              if (done || decoding || now - lastFrame < 240 || buf == null) return;
              lastFrame = now;
              decoding = true;
              byte[] y = Arrays.copyOf(buf, s.width * s.height);
              worker.execute(
                  () -> {
                    try {
                      PlanarYUVLuminanceSource src =
                          new PlanarYUVLuminanceSource(
                              y, s.width, s.height, 0, 0, s.width, s.height, false);
                      String code = decode(src);
                      if (!done && (code.startsWith("VL1|") || code.startsWith("VL2|"))) {
                        done = true;
                        runOnUiThread(
                            () -> {
                              setResult(RESULT_OK, new Intent().putExtra("code", code));
                              finish();
                            });
                      }
                    } catch (Exception ignored) {
                    } finally {
                      decoding = false;
                    }
                  });
            });
      cam.startPreview();
    } catch (Exception e) {
      release();
      caption.setText("相机不可用，请检查权限或从相册选择");
    }
  }

  static String decode(LuminanceSource src) throws Exception {
    Map<DecodeHintType, Object> hints = new EnumMap<>(DecodeHintType.class);
    hints.put(DecodeHintType.TRY_HARDER, Boolean.TRUE);
    return new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(src)), hints).getText();
  }

  void snap() {
    if (cam == null || shooting) return;
    shooting = true;
    caption.setText("正在处理…");
    try {
      cam.takePicture(
          null,
          null,
          (bytes, c) ->
              worker.execute(
                  () -> {
                    try {
                      byte[] jpeg = compress(bytes, angle);
                      try (FileOutputStream out = openFileOutput("capture.jpg", MODE_PRIVATE)) {
                        out.write(jpeg);
                      }
                      runOnUiThread(
                          () -> {
                            setResult(RESULT_OK);
                            finish();
                          });
                    } catch (Exception e) {
                      runOnUiThread(
                          () -> {
                            caption.setText("处理失败，请重试");
                            shooting = false;
                            if (cam != null) cam.startPreview();
                          });
                    }
                  }));
    } catch (Exception e) {
      shooting = false;
      caption.setText("未拍到图片，请重试");
    }
  }

  static Bitmap limited(byte[] data) {
    BitmapFactory.Options o = new BitmapFactory.Options();
    o.inJustDecodeBounds = true;
    BitmapFactory.decodeByteArray(data, 0, data.length, o);
    if (o.outWidth <= 0 || o.outHeight <= 0) throw new IllegalArgumentException("无法读取图片");
    o.inJustDecodeBounds = false;
    o.inSampleSize = 1;
    while (Math.max(o.outWidth, o.outHeight) / o.inSampleSize > 3000) o.inSampleSize *= 2;
    return BitmapFactory.decodeByteArray(data, 0, data.length, o);
  }

  static byte[] compress(byte[] data, int angle) {
    Bitmap bmp = limited(data);
    Matrix m = new Matrix();
    float f = Math.min(1f, 1800f / Math.max(bmp.getWidth(), bmp.getHeight()));
    m.postScale(f, f);
    m.postRotate(angle);
    Bitmap pic = Bitmap.createBitmap(bmp, 0, 0, bmp.getWidth(), bmp.getHeight(), m, true);
    ByteArrayOutputStream out = new ByteArrayOutputStream();
    pic.compress(Bitmap.CompressFormat.JPEG, 88, out);
    if (bmp != pic) bmp.recycle();
    pic.recycle();
    return out.toByteArray();
  }

  void release() {
    if (cam != null) {
      try {
        cam.setPreviewCallback(null);
        cam.stopPreview();
      } catch (Exception ignored) {
      }
      cam.release();
      cam = null;
    }
  }

  @Override
  public void onSurfaceTextureAvailable(SurfaceTexture t, int w, int h) {
    open();
  }

  @Override
  public boolean onSurfaceTextureDestroyed(SurfaceTexture t) {
    release();
    return true;
  }

  @Override
  public void onSurfaceTextureSizeChanged(SurfaceTexture t, int w, int h) {
    if (!shooting && !done) {
      release();
      open();
    }
  }

  @Override
  public void onSurfaceTextureUpdated(SurfaceTexture t) {}

  @Override
  protected void onResume() {
    super.onResume();
    open();
    if (live) {
      try {
        android.content.SharedPreferences p = getSharedPreferences("bridge", 0);
        stream =
            new Link(p.getString("host", ""), p.getString("pin", ""), p.getString("token", ""));
        timer.post(tick);
      } catch (Exception e) {
        caption.setText("请重新配对");
      }
    }
  }

  @Override
  protected void onPause() {
    timer.removeCallbacks(tick);
    Link current = stream;
    stream = null;
    if (current != null)
      worker.execute(
          () -> {
            try {
              current.send("frame", new byte[0]);
            } catch (Exception ignored) {
            }
          });
    release();
    super.onPause();
  }

  @Override
  protected void onDestroy() {
    worker.shutdown();
    super.onDestroy();
  }
}
