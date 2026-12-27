package cn.vibelink.community;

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
  final String host, pin, token, query;
  final boolean remote;
  final SSLSocketFactory socketFactory;

  Link(String host, String pin, String token) throws Exception {
    String base = host, q = "";
    int qm = host.indexOf('?');
    if (host.startsWith("https://") && qm > 0) {
      base = host.substring(0, qm);
      q = host.substring(qm + 1);
      host = base;
    }
    this.remote = host.startsWith("https://");
    this.pin = pin;
    this.token = token;
    this.query = q;
    if (remote) {
      // 外网模式（VL2）：host 是电脑端给出的完整 https 基地址（可带 ?sharecode=... 查询串）。
      // TLS 由系统证书库校验，不再固定电脑自签名证书。
      while (base.endsWith("/")) base = base.substring(0, base.length() - 1);
      if (!base.matches("https://[A-Za-z0-9.-]+(:\\d{1,5})?") || (q.length() > 0 && !q.matches("[A-Za-z0-9_=&%.+-]+")))
        throw new IOException("请扫描电脑端右侧的配对码");
      this.host = base;
      this.socketFactory = null;
      return;
    }
    if (!host.matches(
            "(?:192\\.168|10\\.\\d{1,3}|172\\.(?:1[6-9]|2\\d|3[01]))\\.\\d{1,3}\\.\\d{1,3}")
        || !pin.matches("[0-9a-f]{64}")
        || !InetAddress.getByName(host).isSiteLocalAddress()) throw new IOException("请扫描电脑端右侧的配对码");
    this.host = host;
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

  /** 用于界面展示的简短主机名：外网模式下去掉 https:// 前缀与查询串。 */
  String shortHost() {
    return remote ? host.substring("https://".length()) : host;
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
    String host, pin = "", key;
    if (a.length == 4 && a[0].equals("VL1")) {
      host = a[1];
      pin = a[2];
      key = a[3];
    } else if (a.length == 3 && a[0].equals("VL2")) {
      host = a[1];
      key = a[2];
    } else throw new IOException("请扫描电脑端右侧的配对码");
    if (!key.matches("[a-zA-Z0-9_-]{25,40}")) throw new IOException("请扫描电脑端右侧的配对码");
    Link l = new Link(host, pin, "");
    JSONObject res = l.post("pair", new JSONObject().put("device", "Android").put("key", key));
    String t = res.getString("token");
    prefs.edit().putString("host", host).putString("pin", pin).putString("token", t).apply();
    return new Link(host, pin, t);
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
    String address;
    if (remote) {
      address = host + "/" + route;
      if (!query.isEmpty()) address += (route.indexOf('?') >= 0 ? "&" : "?") + query;
    } else {
      address = "https://" + host + ":17662/" + route;
    }
    HttpsURLConnection c = (HttpsURLConnection) new URL(address).openConnection(Proxy.NO_PROXY);
    if (!remote) {
      c.setSSLSocketFactory(socketFactory);
      c.setHostnameVerifier(
          (h, s) -> {
            try {
              return host.equals(h) && match(s.getPeerCertificates()[0]);
            } catch (Exception e) {
              return false;
            }
          });
    }
    c.setInstanceFollowRedirects(false);
    c.setConnectTimeout(remote ? 8000 : 3500);
    c.setReadTimeout(
        route.startsWith("state") || route.equals("frame") || route.equals("screen") || route.equals("alerts")
            ? (remote ? 12000 : 4500)
            : 35000);
    c.setUseCaches(false);
    c.setRequestMethod("POST");
    c.setDoOutput(true);
    c.setRequestProperty(
        "Content-Type",
        route.startsWith("voice") || route.startsWith("upload") || route.startsWith("frame")
            ? "application/octet-stream"
            : "application/json");
    if (!token.isEmpty())
      c.setRequestProperty(remote ? "X-VL-Auth" : "Authorization", "Bearer " + token);
    if (remote) {
      try {
        c.setRequestProperty("Connection", "close");
      } catch (Exception ignored) {
      }
    }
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
    } catch (SocketTimeoutException | ConnectException | NoRouteToHostException | UnknownHostException e) {
      throw new IOException("连接超时，请检查电脑端外网模式是否在运行");
    } finally {
      c.disconnect();
    }
  }
}
