package cn.vibelink.community;

import android.app.*;
import android.content.*;
import android.database.Cursor;
import android.graphics.*;
import android.media.MediaMetadataRetriever;
import android.net.Uri;
import android.os.*;
import android.provider.*;
import android.widget.*;
import java.io.*;
import java.util.*;
import org.json.*;

final class Transfers {
  static final int SAVE = 45;
  private JSONObject offered;
  static final int FILES = 40, MOVIE = 41, RECORD = 42, LIVE = 43, ATTACH = 44;
  static final long LIMIT = 2L * 1024 * 1024 * 1024;
  final Main m;
  final HashMap<String, ArrayList<JSONObject>> bundles = new HashMap<>();
  String target;
  volatile boolean cancelled;
  AlertDialog dialog;
  long last;

  Transfers(Main m) {
    this.m = m;
  }

  ArrayList<JSONObject> items(String key) {
    if (!bundles.containsKey(key)) bundles.put(key, new ArrayList<>());
    return bundles.get(key);
  }

  boolean empty() {
    return items(m.TO[m.selected]).isEmpty();
  }

  JSONArray ids(String key) {
    JSONArray ids = new JSONArray();
    for (JSONObject item : items(key)) ids.put(item.optString("id"));
    return ids;
  }

  String attached() {
    ArrayList<JSONObject> list = items(m.TO[m.selected]);
    return list.isEmpty() ? "" : list.size() + " 个附件 · " + list.get(0).optString("name");
  }

  void menu() {
    if (m.holding || m.working || m.posting) return;
    if (!m.online) {
      m.toast("请先连接电脑");
      return;
    }
    if (!m.info.has("version")) {
      m.toast("请先更新电脑端到 1.2");
      return;
    }
    target = m.TO[m.selected];
    ArrayList<String> labels =
        new ArrayList<>(Arrays.asList("传文件到电脑 · 支持多选", "录制视频传到电脑", "视频取帧 · 拼图问 AI", "实时画面 · 投到电脑"));
    labels.add("接收电脑文件");
    if (m.selected != 0) labels.add("附加文件给 " + m.LABEL[m.selected]);
    new AlertDialog.Builder(m)
        .setTitle("文件和视频")
        .setItems(
            labels.toArray(new String[0]),
            (a, i) -> {
              switch (i) {
                case 0:
                  pick(FILES);
                  break;
                case 1:
                  record();
                  break;
                case 2:
                  pick(MOVIE);
                  break;
                case 3:
                  m.camera(LIVE);
                  break;
                case 4:
                  receive();
                  break;
                case 5:
                  pick(ATTACH);
                  break;
              }
            })
        .show();
  }

  void receive() {
    if (m.working || m.posting || m.holding || !m.online) return;
    Link current = m.link;
    m.working = true;
    m.net.execute(() -> {
      try {
        JSONObject file = current.post("receive", new JSONObject());
        m.main.post(() -> {
          m.working = false;
          if (m.isDestroyed() || current != m.link) return;
          offered = file;
          try {
            m.startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT)
                .setType("application/octet-stream").addCategory(Intent.CATEGORY_OPENABLE)
                .putExtra(Intent.EXTRA_TITLE, file.optString("name")), SAVE);
          } catch (ActivityNotFoundException e) {
            offered = null;
            m.toast("无法打开系统文件选择器");
          }
        });
      } catch (Exception e) {
        m.main.post(() -> { m.working = false; m.toast(m.err(e)); });
      }
    });
  }

  void save(Uri uri) {
    JSONObject file = offered;
    offered = null;
    if (uri == null || file == null || !"content".equals(uri.getScheme())) return;
    Link current = m.link;
    m.working = true;
    m.holdLabel.setText("正在接收…");
    m.net.execute(() -> {
      String result;
      try (OutputStream out = m.getContentResolver().openOutputStream(uri, "w")) {
        if (out == null) throw new IOException("无法保存文件");
        long size = file.getLong("size");
        long offset = 0;
        while (offset < size) {
          if (cancelled || m.link != current) throw new IOException("接收已中止");
          JSONObject part = current.post("receive", m.object("id", file.getString("id"), "offset", offset));
          byte[] data = android.util.Base64.decode(part.getString("data"), 0);
          if (data.length == 0 || offset + data.length > size) throw new IOException("文件长度已变化");
          out.write(data);
          offset += data.length;
          long percent = offset * 100 / size;
          m.main.post(() -> m.holdLabel.setText("接收 " + percent + "%"));
        }
        result = "已保存 " + file.getString("name");
      } catch (Exception e) {
        result = "文件接收未完成 · " + m.err(e);
      }
      String message = result;
      m.main.post(() -> {
        m.working = false;
        m.holdLabel.setText("按住说话");
        m.toast(message);
      });
    });
  }

  void pick(int code) {
    try {
      m.startActivityForResult(
          new Intent(Intent.ACTION_OPEN_DOCUMENT)
              .addCategory(Intent.CATEGORY_OPENABLE)
              .setType(code == MOVIE ? "video/*" : "*/*")
              .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, code != MOVIE),
          code);
    } catch (Exception e) {
      m.toast("未找到系统文件选择器");
    }
  }

  void record() {
    if (Build.VERSION.SDK_INT >= 23
        && m.checkSelfPermission(android.Manifest.permission.CAMERA)
            != android.content.pm.PackageManager.PERMISSION_GRANTED) {
      m.requestPermissions(new String[] {android.Manifest.permission.CAMERA}, RECORD);
      return;
    }
    try {
      m.startActivityForResult(
          new Intent(MediaStore.ACTION_VIDEO_CAPTURE).putExtra(MediaStore.EXTRA_SIZE_LIMIT, LIMIT),
          RECORD);
    } catch (Exception e) {
      m.toast("无法打开录像，请先录好再选择文件");
    }
  }

  void result(int code, Intent intent) {
    if (intent == null) return;
    ArrayList<Uri> uris = new ArrayList<>();
    if (intent.getClipData() != null) {
      ClipData list = intent.getClipData();
      for (int i = 0; i < list.getItemCount(); i++) uris.add(list.getItemAt(i).getUri());
    } else if (intent.getData() != null) uris.add(intent.getData());
    for (Uri u : uris)
      if (u == null || !"content".equals(u.getScheme())) {
        m.toast("请从系统文件选择器重新选择");
        return;
      }
    if (uris.isEmpty()) {
      m.toast("未获取文件，请从相册或文件管理器选择");
      return;
    }
    String key = target == null ? m.TO[m.selected] : target;
    int index = Arrays.asList(m.TO).indexOf(key);
    if (index < 0) {
      m.toast("目标已更改，请重新选择");
      return;
    }
    if (code == MOVIE) {
      frames(uris.get(0), key);
      return;
    }
    boolean attach = code == ATTACH;
    if (uris.size() > 32 || attach && items(key).size() + uris.size() > 8) {
      m.toast(attach ? "每条消息最多 8 个附件" : "每次最多选择 32 个文件");
      return;
    }
    String note =
        attach
            ? "原件会保存在电脑收件箱。点发送后，编程助手收到文件路径，聊天接口收到小型 UTF-8 文本内容。视频分析请选「视频取帧」。"
            : "仅保存原件到配对电脑的「文件收件箱」，包含文件原有元数据。每个文件最大 2 GiB。";
    m.confirm(
        "传输 " + uris.size() + " 个文件？",
        note,
        attach ? "传输并附加" : "开始传输",
        () -> upload(uris, key, attach));
  }

  void check() throws IOException {
    if (cancelled || m.isDestroyed() || Thread.currentThread().isInterrupted())
      throw new IOException("已取消，传完的文件会保留");
  }

  void progress(String message) {
    m.main.post(
        () -> {
          if (dialog != null && dialog.isShowing()) dialog.setMessage(message);
        });
  }

  void begin(String title) {
    m.working = true;
    cancelled = false;
    dialog =
        new AlertDialog.Builder(m)
            .setTitle(title)
            .setMessage("正在准备…")
            .setCancelable(false)
            .setNegativeButton(
                "取消",
                (a, i) -> {
                  cancelled = true;
                  m.toast("正在取消…");
                })
            .show();
  }

  void end(String message) {
    m.main.post(
        () -> {
          if (m.isDestroyed()) return;
          m.working = false;
          if (dialog != null) dialog.dismiss();
          dialog = null;
          m.showImage();
          m.toast(message);
          m.refresh();
        });
  }

  JSONObject one(Link link, Uri uri, String title) throws Exception {
    ContentResolver cr = m.getContentResolver();
    String name = "attachment.bin";
    long size = -1;
    try (Cursor c =
        cr.query(
            uri,
            new String[] {OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE},
            null,
            null,
            null)) {
      if (c != null && c.moveToFirst()) {
        if (!c.isNull(0)) name = c.getString(0);
        if (!c.isNull(1)) size = c.getLong(1);
      }
    }
    if (size > LIMIT) throw new IOException("单个文件最大 2 GiB");
    final String label = title + "   " + name;
    progress(label);
    File temp = null;
    try {
      if (size < 0) {
        temp = File.createTempFile("upload", ".part", m.getCacheDir());
        try (InputStream in = cr.openInputStream(uri);
            OutputStream out = new FileOutputStream(temp)) {
          byte[] buf = new byte[65536];
          int n;
          long total = 0;
          while ((n = in.read(buf)) != -1) {
            check();
            if ((total += n) > LIMIT) throw new IOException("单个文件最大 2 GiB");
            out.write(buf, 0, n);
          }
        }
        size = temp.length();
      }
      final long bytes = size;
      try (InputStream input = temp != null ? new FileInputStream(temp) : cr.openInputStream(uri)) {
        JSONObject out =
            link.stream(
                "upload?name=" + Uri.encode(name),
                input,
                size,
                pos -> {
                  check();
                  long now = SystemClock.elapsedRealtime();
                  if (now - last > 180 || pos == bytes) {
                    last = now;
                    progress(
                        label
                            + "\n\n"
                            + (pos * 100 / Math.max(bytes, 1))
                            + "%  ·  "
                            + String.format(
                                Locale.US, "%.1f / %.1f MiB", pos / 1048576d, bytes / 1048576d));
                  }
                });
        if (out.getLong("size") != size) throw new IOException("文件大小不符");
        return out;
      }
    } finally {
      if (temp != null) temp.delete();
    }
  }

  void upload(List<Uri> uris, String key, boolean attach) {
    if (m.working || m.posting || m.link == null) return;
    Link link = m.link;
    begin("正在传到电脑");
    m.net.execute(
        () -> {
          int done = 0;
          try {
            for (Uri uri : uris) {
              check();
              JSONObject out = one(link, uri, (done + 1) + " / " + uris.size());
              done++;
              if (attach) m.main.post(() -> items(key).add(out));
            }
            end("已传 " + done + " 个文件" + (attach ? "，点箭头发给 AI" : "，在电脑收件箱查看"));
          } catch (Exception e) {
            end("已完成 " + done + " 个 · " + (cancelled ? "已取消" : m.err(e)));
          }
        });
  }

  void frames(Uri uri, String key) {
    begin("提取视频画面");
    m.net.execute(
        () -> {
          MediaMetadataRetriever reader = new MediaMetadataRetriever();
          Bitmap sheet = null;
          try {
            reader.setDataSource(m, uri);
            long duration =
                Long.parseLong(
                    reader.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION));
            if (duration <= 0) throw new IOException("无法读取视频时长");
            sheet = Bitmap.createBitmap(1440, 1440, Bitmap.Config.ARGB_8888);
            Canvas c = new Canvas(sheet);
            c.drawColor(Main.INK);
            Paint p = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
            p.setTextSize(24);
            for (int i = 0; i < 6; i++) {
              check();
              progress("抽取第 " + (i + 1) + " / 6 帧");
              long t = duration * 1000L * (2 * i + 1) / 12;
              Bitmap frame =
                  Build.VERSION.SDK_INT >= 27
                      ? reader.getScaledFrameAtTime(
                          t, MediaMetadataRetriever.OPTION_CLOSEST, 720, 440)
                      : reader.getFrameAtTime(t, MediaMetadataRetriever.OPTION_CLOSEST);
              if (frame == null) throw new IOException("视频解码失败，请换一个视频");
              float s = Math.min(712f / frame.getWidth(), 440f / frame.getHeight());
              float w = s * frame.getWidth(),
                  h = s * frame.getHeight(),
                  x = 720 * (i % 2) + (720 - w) / 2,
                  y = 480 * (i / 2) + (440 - h) / 2;
              c.drawBitmap(frame, null, new RectF(x, y, x + w, y + h), p);
              frame.recycle();
              p.setColor(Main.LIME);
              c.drawText(
                  String.format(Locale.US, "%02d   %.2f s", i + 1, t / 1000000d),
                  720 * (i % 2) + 16,
                  480 * (i / 2) + 470,
                  p);
            }
            check();
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            sheet.compress(Bitmap.CompressFormat.JPEG, 90, buf);
            byte[] jpeg = buf.toByteArray();
            m.main.post(
                () -> {
                  int i = Arrays.asList(m.TO).indexOf(key);
                  if (i >= 0 && !cancelled && !m.isDestroyed()) m.images[i] = jpeg;
                });
            end("已生成 6 帧拼图，点图预览后再发送");
          } catch (Exception | OutOfMemoryError e) {
            end(cancelled ? "已取消" : "视频取帧失败，请尝试较低分辨率的视频");
          } finally {
            try {
              reader.release();
            } catch (Exception ignored) {
            }
            if (sheet != null) sheet.recycle();
          }
        });
  }
}
