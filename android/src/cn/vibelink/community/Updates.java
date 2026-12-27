package cn.vibelink.community;

import android.content.*;
import android.content.pm.*;
import android.net.Uri;
import android.os.Build;
import android.os.SystemClock;
import android.provider.Settings;
import android.util.Base64;
import java.io.*;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.Locale;

@SuppressWarnings("deprecation")
final class Updates {
  private final Main app;
  private String checked = "";
  private boolean checking, awaitingPermission;
  private long retryAt;

  Updates(Main app) {
    this.app = app;
  }

  private String hash(File file) throws Exception {
    MessageDigest digest = MessageDigest.getInstance("SHA-256");
    try (FileInputStream in = new FileInputStream(file)) {
      byte[] buf = new byte[16384];
      int n;
      while ((n = in.read(buf)) != -1) digest.update(buf, 0, n);
    }
    StringBuilder result = new StringBuilder();
    for (byte b : digest.digest()) result.append(String.format(Locale.US, "%02x", b & 255));
    return result.toString();
  }

  private String prepare(Link link, String expected) throws Exception {
    File file = UpdateProvider.apk(app);
    if (expected.equals(hash(new File(app.getApplicationInfo().sourceDir)))) {
      if (file.exists()) file.delete();
      return "";
    }
    if (!file.exists() || !expected.equals(hash(file))) {
      byte[] apk = Base64.decode(link.send("update", new byte[0]).getString("apk"), Base64.DEFAULT);
      try (FileOutputStream out = new FileOutputStream(file)) {
        out.write(apk);
      }
    }
    if (!expected.equals(hash(file))) throw new IOException("更新包校验失败");
    PackageManager pm = app.getPackageManager();
    PackageInfo installed = pm.getPackageInfo(app.getPackageName(), PackageManager.GET_SIGNATURES);
    PackageInfo next = pm.getPackageArchiveInfo(file.getPath(), PackageManager.GET_SIGNATURES);
    if (next == null || !installed.packageName.equals(next.packageName)
        || next.signatures == null || next.signatures.length == 0
        || !Arrays.equals(installed.signatures, next.signatures)) {
      file.delete();
      throw new IOException("更新包名称或签名不匹配，已取消安装");
    }
    return next.versionCode > installed.versionCode ? next.versionName : "";
  }

  void check(boolean manual) {
    String sha = app.info.optString("apkSha256");
    if (!app.online || !sha.matches("[a-f0-9]{64}")) {
      if (manual) app.toast("请先连接支持更新的电脑端");
      return;
    }
    if (checking || awaitingPermission) return;
    if (!manual && (sha.equals(checked) || SystemClock.elapsedRealtime() < retryAt
        || app.working || app.holding || app.posting || !app.visible)) return;
    checking = true;
    Link link = app.link;
    app.net.execute(() -> {
      try {
        String version = prepare(link, sha);
        app.main.post(() -> {
          checking = false;
          if (app.isDestroyed() || app.link != link || !app.visible) return;
          if (!manual && (app.working || app.holding || app.posting)) return;
          checked = sha;
          if (!version.isEmpty()) {
            app.confirm("声桥 " + version + " 已下载", "已验证安装包和签名。覆盖安装将保留配对和设置。",
                "安装更新", this::install);
          } else if (manual) app.toast("已是最新版本");
        });
      } catch (Exception e) {
        app.main.post(() -> {
          checking = false;
          retryAt = SystemClock.elapsedRealtime() + 60000;
          if (manual && !app.isDestroyed()) app.toast(app.err(e));
        });
      }
    });
  }

  void resume() {
    if (!awaitingPermission) return;
    awaitingPermission = false;
    if (Build.VERSION.SDK_INT >= 26 && app.getPackageManager().canRequestPackageInstalls()) install();
    else app.toast("需要允许声桥安装应用，稍后可在「设置与历史」重试");
  }

  private void install() {
    try {
      if (Build.VERSION.SDK_INT >= 26 && !app.getPackageManager().canRequestPackageInstalls()) {
        awaitingPermission = true;
        app.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
            Uri.parse("package:" + app.getPackageName())));
        return;
      }
      app.startActivity(new Intent(Intent.ACTION_VIEW)
          .setDataAndType(UpdateProvider.URI, "application/vnd.android.package-archive")
          .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION));
    } catch (ActivityNotFoundException | SecurityException e) {
      awaitingPermission = false;
      app.toast("无法打开系统安装器，请检查安装权限");
    }
  }
}
