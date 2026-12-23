package cn.vibelink.remote;

import android.content.SharedPreferences;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.security.cert.*;
import java.util.Locale;
import javax.net.ssl.*;
import org.json.JSONObject;

final class Link {
  final String host, pin, token;
  final SSLSocketFactory socketFactory;

  Link(String host, String pin, String token) throws Exception {
    if (!host.matches(
            "(?:192\\.168|10\\.\\d{1,3}|172\\.(?:1[6-9]|2\\d|3[01]))\\.\\d{1,3}\\.\\d{1,3}")
        || !pin.matches("[0-9a-f]{64}")
        || !InetAddress.getByName(host).isSiteLocalAddress()) throw new IOException("请扫描电脑端右侧的配对码");
    this.host = host;
    this.pin = pin;
    this.token = token;
    SSLContext sc = SSLContext.getInstance("TLS");
    sc.init(
        null,
        new TrustManager[] {
          new X509TrustManager() {
            public X509Certificate[] getAcceptedIssuers() {
              return new X509Certificate[0];
            }

            public void checkClientTrusted(X509Certificate[] chain, String type)
                throws CertificateException {
              throw new CertificateException();
            }

            public void checkServerTrusted(X509Certificate[] chain, String type)
                throws CertificateException {
              if (chain == null || chain.length == 0 || !match(chain[0]))
                throw new CertificateException("电脑证书不匹配");
            }
          }
        },
        new SecureRandom());
    socketFactory = sc.getSocketFactory();
  }

  boolean match(java.security.cert.Certificate cert) {
    try {
      StringBuilder sb = new StringBuilder();
      for (byte b : MessageDigest.getInstance("SHA-256").digest(cert.getEncoded()))
        sb.append(String.format(Locale.US, "%02x", b & 255));
      return pin.equals(sb.toString());
    } catch (Exception e) {
      return false;
    }
  }

  static Link pair(String code, SharedPreferences prefs) throws Exception {
    String[] a = code.split("\\|", -1);
    if (a.length != 4 || !a[0].equals("VL1") || !a[3].matches("[a-zA-Z0-9_-]{25,40}"))
      throw new IOException("请扫描电脑端右侧的配对码");
    Link l = new Link(a[1], a[2], "");
    JSONObject res = l.post("pair", new JSONObject().put("device", "Android").put("key", a[3]));
    String t = res.getString("token");
    prefs.edit().putString("host", a[1]).putString("pin", a[2]).putString("token", t).apply();
    return new Link(a[1], a[2], t);
  }

  JSONObject post(String route, JSONObject data) throws Exception {
    return send(route, data.toString().getBytes(StandardCharsets.UTF_8));
  }

  JSONObject send(String route, byte[] data) throws Exception {
    return stream(route, new ByteArrayInputStream(data), data.length, null);
  }

  interface Meter {
    void update(long position) throws IOException;
  }

  JSONObject stream(String route, InputStream data, long length, Meter meter) throws Exception {
    HttpsURLConnection c =
        (HttpsURLConnection)
            new URL("https://" + host + ":17662/" + route).openConnection(Proxy.NO_PROXY);
    c.setSSLSocketFactory(socketFactory);
    c.setHostnameVerifier(
        (h, s) -> {
          try {
            return host.equals(h) && match(s.getPeerCertificates()[0]);
          } catch (Exception e) {
            return false;
          }
        });
    c.setInstanceFollowRedirects(false);
    c.setConnectTimeout(3500);
    c.setReadTimeout(route.startsWith("state") || route.equals("frame") ? 4500 : 35000);
    c.setUseCaches(false);
    c.setRequestMethod("POST");
    c.setDoOutput(true);
    c.setRequestProperty(
        "Content-Type",
        route.startsWith("voice") || route.startsWith("upload") || route.startsWith("frame")
            ? "application/octet-stream"
            : "application/json");
    if (!token.isEmpty()) c.setRequestProperty("Authorization", "Bearer " + token);
    c.setFixedLengthStreamingMode(length);
    try {
      try (OutputStream os = c.getOutputStream()) {
        byte[] chunk = new byte[(int) Math.min(65536, length)];
        long position = 0;
        while (position < length) {
          int count = data.read(chunk, 0, (int) Math.min(length - position, chunk.length));
          if (count < 0) throw new IOException("文件大小已经变化，请重新选择");
          if (meter != null) meter.update(position);
          os.write(chunk, 0, count);
          position += count;
        }
        if (meter != null) meter.update(position);
      }
      int status = c.getResponseCode();
      if (status == 401) throw new IOException("配对已撤销，请重新扫码");
      if (status == 413) throw new IOException("内容太大，请重试");
      if (status != 200 && status != 400 && status != 500)
        throw new IOException("电脑暂时无法接收 · " + status);
      try (InputStream is = status == 200 ? c.getInputStream() : c.getErrorStream()) {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int n;
        while ((n = is.read(buf)) != -1) {
          out.write(buf, 0, n);
          if (out.size() > 4800000) throw new IOException("响应过大");
        }
        JSONObject r = new JSONObject(out.toString("UTF-8"));
        if (r.has("error")) throw new IOException(r.getString("error"));
        return r;
      }
    } catch (SSLException e) {
      throw new IOException("证书验证失败，请重新配对");
    } catch (SocketTimeoutException | ConnectException | NoRouteToHostException e) {
      throw new IOException("连接超时，请检查电脑和 Wi-Fi");
    } finally {
      c.disconnect();
    }
  }
}
