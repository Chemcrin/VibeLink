package cn.vibelink.remote;

import android.Manifest;
import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.graphics.*;
import android.graphics.drawable.GradientDrawable;
import android.media.*;
import android.os.*;
import android.text.*;
import android.util.Base64;
import android.view.*;
import android.widget.*;
import com.google.zxing.RGBLuminanceSource;
import java.io.*;
import java.util.*;
import java.util.concurrent.*;
import org.json.*;

@SuppressWarnings("deprecation")
public class Main extends Activity {
  static final int INK = 0xff152622,
      LIME = 0xffb8f56e,
      BG = 0xfff1f4ef,
      SOFT = 0xffe2eadf,
      GREY = 0xff63746d,
      WHITE = Color.WHITE,
      WARM = 0xffffd5ad,
      GREEN = 0xff327343;
  String[] TO = {"pc", "gpt", "ds"}, LABEL = {"电脑输入", "Codex", "DeepSeek"};
  boolean[] acceptsImages = {true, true, true};
  LinearLayout switcher, split;
  HorizontalScrollView strip;
  boolean wide;
  int micRate = 16000;
  static final int SCAN = 10, SHOT = 11, PICK = 12, READ = 13, VOICE = 14;
  Handler main = new Handler(Looper.getMainLooper());
  ExecutorService net = Executors.newFixedThreadPool(3);
  SharedPreferences prefs;
  Link link;
  JSONObject info = new JSONObject(), agents = new JSONObject();
  String rev = "", lastAsked = "", pcNotice = "", fault = "正在连接", desktopNote = "";
  boolean visible, online, posting, polling, quick, asking, working;
  int selected;
  String[] drafts = {"", "", ""};
  byte[][] images = new byte[3][];
  String holdTarget;
  int holdTab;
  volatile boolean holding, cancelled;
  LinearLayout root, body, log, voice, top, attachment;
  TextView status, note, place, sub, taskControl, holdLabel, ask, thumbTitle;
  TextView[] tabs = new TextView[3];
  ScrollView scroll;
  EditText input;
  ImageView thumbnail;
  Glyph mic, send;
  Switch fast;
  View empty, composer;
  Toast toast;
  Runnable ticker =
      new Runnable() {
        public void run() {
          if (!visible) return;
          if (link != null && !polling) poll();
          main.postDelayed(this, online ? 950 : 1800);
        }
      };

  int d(float n) {
    return Math.round(n * getResources().getDisplayMetrics().density);
  }

  LinearLayout.LayoutParams lp(int w, int h) {
    return new LinearLayout.LayoutParams(w, h);
  }

  LinearLayout.LayoutParams grow(int w, int h) {
    return new LinearLayout.LayoutParams(w, h, 1);
  }

  LinearLayout line(int direction) {
    LinearLayout v = new LinearLayout(this);
    v.setOrientation(direction);
    v.setGravity(Gravity.CENTER_VERTICAL);
    return v;
  }

  GradientDrawable bg(int color, int radius) {
    GradientDrawable b = new GradientDrawable();
    b.setCornerRadius(d(radius));
    b.setColor(color);
    return b;
  }

  void pad(View v, int x, int y) {
    v.setPadding(d(x), d(y), d(x), d(y));
  }

  TextView txt(String t, int size, int color, boolean bold) {
    TextView v = new TextView(this);
    v.setText(t);
    v.setTextSize(size);
    v.setTextColor(color);
    v.setGravity(Gravity.CENTER_VERTICAL);
    v.setIncludeFontPadding(false);
    if (bold) v.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
    return v;
  }

  TextView button(String s, int color, int back, int size) {
    TextView v = txt(s, size, color, true);
    v.setGravity(17);
    v.setBackground(bg(back, 18));
    pad(v, 12, 8);
    return v;
  }

  void gap(LinearLayout l, int n) {
    l.addView(new Space(this), lp(d(n), d(n)));
  }

  void toast(String s) {
    if (toast != null) toast.cancel();
    toast = Toast.makeText(this, s, Toast.LENGTH_SHORT);
    toast.show();
  }

  String err(Exception e) {
    String s = e.getMessage();
    return s != null && s.matches("(?s).*[\u3400-\u9fff].*") ? s : "无法连接电脑，请检查 Wi-Fi 和配对状态";
  }

  void buzz(int ms) {
    try {
      ((Vibrator) getSystemService(VIBRATOR_SERVICE)).vibrate(ms);
    } catch (Exception ignored) {
    }
  }

  void confirm(String title, String detail, String label, Runnable yes) {
    new AlertDialog.Builder(this)
        .setTitle(title)
        .setMessage(detail)
        .setNegativeButton("取消", null)
        .setPositiveButton(label, (a, b) -> yes.run())
        .show();
  }

  @Override
  public void onCreate(Bundle state) {
    super.onCreate(state);
    getWindow().setStatusBarColor(INK);
    getWindow().setNavigationBarColor(BG);
    prefs = getSharedPreferences("bridge", 0);
    try {
      if (prefs.contains("token"))
        link =
            new Link(
                prefs.getString("host", ""),
                prefs.getString("pin", ""),
                prefs.getString("token", ""));
    } catch (Exception ignored) {
    }
    if (link == null) welcome();
    else home();
  }

  @Override
  protected void onResume() {
    super.onResume();
    visible = true;
    main.removeCallbacks(ticker);
    main.post(ticker);
  }

  @Override
  protected void onPause() {
    visible = false;
    main.removeCallbacks(ticker);
    if (holding) {
      cancelled = true;
      holding = false;
    }
    super.onPause();
  }

  @Override
  protected void onDestroy() {
    net.shutdownNow();
    super.onDestroy();
  }

  static void insets(View view) {
    if (Build.VERSION.SDK_INT >= 35) {
      view.setOnApplyWindowInsetsListener(
          (v, w) -> {
            android.graphics.Insets b =
                w.getInsets(
                    WindowInsets.Type.systemBars()
                        | WindowInsets.Type.displayCutout()
                        | WindowInsets.Type.ime());
            v.setPadding(b.left, b.top, b.right, b.bottom);
            return WindowInsets.CONSUMED;
          });
    }
  }

  void adaptive() {
    if (split == null) return;
    int width = getResources().getConfiguration().screenWidthDp;
    int height = getResources().getConfiguration().screenHeightDp;
    wide = width >= 720 || (width >= 500 && width > height);
    if (link == null) {
      welcome();
      return;
    }
    split.setOrientation(wide ? 0 : 1);
    body.setLayoutParams(wide ? grow(0, -1) : grow(-1, 0));
    composer.setLayoutParams(wide ? grow(0, -1) : lp(-1, -2));
    top.setLayoutParams(lp(-1, d(height < 460 ? 46 : 68)));
    if (strip != null) {
      LinearLayout.LayoutParams sw = lp(-1, -2);
      sw.setMargins(d(14), d(height < 460 ? 3 : 14), d(14), d(4));
      strip.setLayoutParams(sw);
    }
    if (tabs[selected] != null)
      tabs[selected].post(
          () -> {
            if (strip != null && selected < tabs.length)
              strip.scrollTo(Math.max(0, tabs[selected].getLeft() - d(12)), 0);
          });
  }

  @Override
  public void onConfigurationChanged(android.content.res.Configuration c) {
    super.onConfigurationChanged(c);
    if (link == null) welcome();
    else {
      rebuildTabs();
      adaptive();
      render(false);
    }
  }

  void base() {
    root = line(1);
    root.setBackgroundColor(BG);
    root.setGravity(Gravity.TOP);
    root.setFocusableInTouchMode(true);
    root.requestFocus();
    top = line(0);
    top.setBackgroundColor(INK);
    pad(top, 20, 0);
    top.addView(new Glyph(this, "wave", LIME), lp(d(28), d(32)));
    gap(top, 10);
    top.addView(txt("声桥", 21, WHITE, true), grow(0, -2));
    status = button("VibeLink", LIME, 0xff263932, 13);
    top.addView(status, lp(-2, d(38)));
    root.addView(top, lp(-1, d(68)));
    FrameLayout frame = new FrameLayout(this);
    frame.setBackgroundColor(INK);
    insets(frame);
    frame.addView(root, new FrameLayout.LayoutParams(-1, -1));
    setContentView(frame);
  }

  void welcome() {
    getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    base();
    int w = getResources().getConfiguration().screenWidthDp;
    int h = getResources().getConfiguration().screenHeightDp;
    boolean side = w >= 720 || w >= 500 && w > h;
    boolean shortView = h < 620;
    LinearLayout welcomePane = line(side ? 0 : 1);
    root.addView(welcomePane, grow(-1, 0));
    LinearLayout hero = line(1);
    hero.setGravity(17);
    hero.setBackgroundColor(INK);
    pad(hero, 24, 10);
    FrameLayout mark = new FrameLayout(this);
    mark.setBackground(bg(LIME, 34));
    mark.addView(new Glyph(this, "scan", INK), new FrameLayout.LayoutParams(d(52), d(52), 17));
    if (!shortView || h >= 500) {
      hero.addView(mark, lp(d(shortView ? 72 : 106), d(shortView ? 72 : 106)));
      gap(hero, shortView ? 12 : 26);
    }
    hero.addView(txt("把手机变成遥控器", shortView ? 19 : 25, WHITE, true));
    gap(hero, 14);
    TextView intro = txt("按住说话，把文字送到电脑。\n拍下眼前的画面，随时问 AI。", 15, 0xffbecdc6, false);
    intro.setLineSpacing(d(5), 1);
    intro.setGravity(17);
    hero.addView(intro);
    welcomePane.addView(hero, side ? grow(0, -1) : grow(-1, 0));
    LinearLayout box = line(1);
    box.setGravity(17);
    pad(box, shortView ? 12 : 24, shortView ? 6 : 20);
    box.addView(txt("先打开电脑端「声桥」", 18, INK, true));
    gap(box, 8);
    box.addView(txt("连接相同 Wi-Fi，扫描电脑右侧的配对码", 14, GREY, false));
    gap(box, 24);
    TextView start = button("扫码连接电脑", INK, LIME, 17);
    start.setOnClickListener(v -> camera(SCAN));
    box.addView(start, lp(-1, d(60)));
    gap(box, 8);
    TextView pick = button("从相册识别配对码", GREY, BG, 14);
    pick.setOnClickListener(v -> pick(READ));
    box.addView(pick, lp(-1, d(46)));
    TextView manual = button("粘贴配对串", GREY, BG, 14);
    manual.setOnClickListener(
        v -> {
          EditText code = new EditText(this);
          code.setHint("从电脑端复制完整配对串");
          code.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
          new AlertDialog.Builder(this)
              .setTitle("从电脑端配对")
              .setView(code)
              .setPositiveButton("连接", (a, i) -> pair(code.getText().toString().trim()))
              .setNegativeButton("取消", null)
              .show();
        });
    box.addView(manual, lp(-1, d(42)));
    ScrollView options = new ScrollView(this);
    options.setFillViewport(true);
    options.addView(box, new ScrollView.LayoutParams(-1, -2));
    welcomePane.addView(options, side ? grow(0, -1) : lp(-1, -2));
  }

  void home() {
    getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    base();
    status.setOnClickListener(v -> settings());
    strip = new HorizontalScrollView(this);
    strip.setFillViewport(true);
    strip.setHorizontalScrollBarEnabled(false);
    switcher = line(0);
    switcher.setBackground(bg(SOFT, 18));
    pad(switcher, 4, 4);
    strip.addView(switcher, new FrameLayout.LayoutParams(-2, -2));
    root.addView(strip, lp(-1, -2));
    rebuildTabs();
    split = line(1);
    root.addView(split, grow(-1, 0));
    body = line(1);
    body.setGravity(Gravity.TOP);
    pad(body, 16, 0);
    split.addView(body, grow(-1, 0));
    LinearLayout row = line(0);
    pad(row, 3, 0);
    note = txt("", 12, GREY, false);
    note.setMaxLines(1);
    note.setEllipsize(TextUtils.TruncateAt.END);
    row.addView(note, grow(0, -2));
    taskControl = button("", INK, SOFT, 12);
    taskControl.setOnClickListener(v -> manage());
    row.addView(taskControl, lp(-2, d(36)));
    fast = new Switch(this);
    fast.setText("松手即输入  ");
    fast.setTextSize(13);
    fast.setTextColor(INK);
    fast.setOnCheckedChangeListener((v, on) -> quick = on);
    row.addView(fast, lp(-2, d(40)));
    body.addView(row, lp(-1, d(48)));
    FrameLayout mid = new FrameLayout(this);
    body.addView(mid, grow(-1, 0));
    LinearLayout intro = line(1);
    intro.setGravity(17);
    empty = intro;
    FrameLayout art = new FrameLayout(this);
    art.setBackground(bg(0xffe2ecdf, 42));
    art.addView(new Glyph(this, "pc", INK), new FrameLayout.LayoutParams(d(43), d(43), 17));
    intro.addView(art, lp(d(84), d(84)));
    gap(intro, 17);
    place = txt("", 20, INK, true);
    place.setGravity(17);
    place.setMaxLines(2);
    intro.addView(place);
    gap(intro, 8);
    sub = txt("", 14, GREY, false);
    sub.setGravity(17);
    sub.setLineSpacing(d(4), 1);
    intro.addView(sub);
    mid.addView(intro, new FrameLayout.LayoutParams(-1, -1));
    scroll = new ScrollView(this);
    log = line(1);
    log.setGravity(Gravity.TOP);
    scroll.addView(log, new ScrollView.LayoutParams(-1, -2));
    mid.addView(scroll, new FrameLayout.LayoutParams(-1, -1));
    ask = button("", INK, WARM, 14);
    ask.setMaxLines(2);
    ask.setOnClickListener(v -> question());
    body.addView(ask, lp(-1, d(54)));
    LinearLayout bottom = line(1);
    composer = bottom;
    pad(bottom, 16, 14);
    split.addView(bottom, lp(-1, -2));
    LinearLayout card = line(1);
    card.setBackground(bg(WHITE, 22));
    pad(card, 12, 8);
    attachment = line(0);
    thumbnail = new ImageView(this);
    thumbnail.setScaleType(ImageView.ScaleType.CENTER_CROP);
    thumbnail.setOnClickListener(v -> preview());
    attachment.addView(thumbnail, lp(d(62), d(58)));
    gap(attachment, 12);
    thumbTitle = txt("点图预览", 14, GREY, false);
    attachment.addView(thumbTitle, grow(0, -2));
    TextView remove = button("移除", INK, SOFT, 13);
    remove.setOnClickListener(
        v -> {
          if (!posting) {
            images[selected] = null;
            showImage();
          }
        });
    attachment.addView(remove, lp(-2, d(38)));
    card.addView(attachment, lp(-1, d(68)));
    LinearLayout edit = line(0);
    input = new EditText(this);
    input.setImeOptions(android.view.inputmethod.EditorInfo.IME_FLAG_NO_EXTRACT_UI);
    input.setTextSize(16);
    input.setTextColor(INK);
    input.setHintTextColor(0xff8b9991);
    input.setBackground(null);
    input.setMaxLines(4);
    input.setMinLines(2);
    input.setGravity(Gravity.CENTER_VERTICAL);
    input.setFilters(new InputFilter[] {new InputFilter.LengthFilter(12000)});
    pad(input, 5, 7);
    edit.addView(input, grow(0, -2));
    gap(edit, 8);
    send = new Glyph(this, "send", WHITE);
    pad(send, 9, 9);
    FrameLayout sendBox = new FrameLayout(this);
    sendBox.setBackground(bg(INK, 17));
    sendBox.addView(send, new FrameLayout.LayoutParams(d(25), d(25), 17));
    sendBox.setContentDescription("发送");
    sendBox.setOnClickListener(v -> submit(false));
    edit.addView(sendBox, lp(d(46), d(46)));
    card.addView(edit, lp(-1, -2));
    bottom.addView(card, lp(-1, -2));
    gap(bottom, 12);
    LinearLayout controls = line(0);
    FrameLayout lens = new FrameLayout(this);
    lens.setBackground(bg(SOFT, 23));
    lens.setContentDescription("拍照或选择图片");
    lens.addView(new Glyph(this, "camera", INK), new FrameLayout.LayoutParams(d(29), d(29), 17));
    lens.setOnClickListener(
        v -> {
          if (holding || posting || working) return;
          new AlertDialog.Builder(this)
              .setTitle("添加画面")
              .setItems(
                  new String[] {"打开相机", "从相册选择"},
                  (a, i) -> {
                    if (i == 0) camera(SHOT);
                    else pick(PICK);
                  })
              .show();
        });
    controls.addView(lens, lp(d(66), d(68)));
    gap(controls, 12);
    voice = line(0);
    voice.setGravity(17);
    voice.setBackground(bg(LIME, 23));
    voice.setClickable(true);
    mic = new Glyph(this, "mic", INK);
    voice.addView(mic, lp(d(26), d(26)));
    gap(voice, 10);
    holdLabel = txt("按住说话", 18, INK, true);
    voice.addView(holdLabel);
    voice.setOnTouchListener(this::touch);
    controls.addView(voice, grow(0, d(68)));
    bottom.addView(controls, lp(-1, -2));
    gap(bottom, 4);
    root.addOnLayoutChangeListener(
        (v, l, t, r, b, ol, ot, orr, ob) -> {
          int h = b - t;
          if (h == ob - ot || h <= 0) return;
          boolean cramped = h < d(405) && !wide;
          top.setVisibility(cramped ? View.GONE : View.VISIBLE);
          if (cramped) input.setMinLines(1);
          else input.setMinLines(2);
          input.setMaxLines(h < d(425) ? 2 : 4);
        });
    showImage();
    adaptive();
    render(true);
  }

  void rebuildTabs() {
    switcher.removeAllViews();
    tabs = new TextView[TO.length];
    boolean dense = TO.length >= 4 && getResources().getConfiguration().screenWidthDp <= 400;
    for (int i = 0; i < TO.length; i++) {
      final int tab = i;
      TextView t = tabs[i] = button(LABEL[i], GREY, 0, dense ? 13 : 14);
      pad(t, dense ? 6 : 10, 0);
      t.setSingleLine(true);
      t.setMinWidth(d(70));
      t.setMaxWidth(d(178));
      t.setEllipsize(TextUtils.TruncateAt.END);
      t.setOnClickListener(
          v -> {
            if (!holding && !working && !posting && !asking && selected != tab) {
              drafts[selected] = input.getText().toString();
              selected = tab;
              input.setText(drafts[selected]);
              input.setSelection(input.length());
              scroll.scrollTo(0, 0);
              showImage();
              render(true);
              scroll.post(() -> scroll.fullScroll(View.FOCUS_DOWN));
              strip.smoothScrollTo(Math.max(0, t.getLeft() - d(12)), 0);
            }
          });
      switcher.addView(t, grow(-2, d(42)));
    }
  }

  void config(JSONArray list) {
    if (list == null || list.length() > 12) return;
    if (posting || working || asking) {
      rev = "";
      return;
    }
    String[] ids = new String[list.length() + 1], names = new String[ids.length];
    boolean[] vision = new boolean[ids.length];
    ids[0] = "pc";
    names[0] = "电脑输入";
    vision[0] = true;
    for (int i = 1; i < ids.length; i++) {
      JSONObject item = list.optJSONObject(i - 1);
      if (item == null) return;
      ids[i] = item.optString("id");
      names[i] = item.optString("label");
      vision[i] = item.optBoolean("images");
    }
    if (Arrays.equals(TO, ids)
        && Arrays.equals(LABEL, names)
        && Arrays.equals(acceptsImages, vision)) return;
    String active = TO[selected];
    drafts[selected] = input.getText().toString();
    String[] text = new String[ids.length];
    byte[][] pics = new byte[ids.length][];
    selected = 0;
    for (int i = 0; i < ids.length; i++) {
      int previous = Arrays.asList(TO).indexOf(ids[i]);
      text[i] = previous < 0 ? "" : drafts[previous];
      pics[i] = previous < 0 ? null : images[previous];
      if (ids[i].equals(active)) selected = i;
    }
    TO = ids;
    LABEL = names;
    acceptsImages = vision;
    drafts = text;
    images = pics;
    rebuildTabs();
    input.setText(drafts[selected]);
    input.setSelection(input.length());
    showImage();
    adaptive();
  }

  void settings() {
    String s =
        info.optString("pc", link.host)
            + "   ·   "
            + link.host
            + "\n\n当前项目   "
            + info.optString("root", "等待连接")
            + "\n语音识别   "
            + info.optString("asr", "等待连接")
            + "\n\n输入使用电脑剪贴板，不会按回车。AI 任务独立于桌面已有对话。保持本页打开可收到问题提醒。";
    new AlertDialog.Builder(this)
        .setTitle("电脑连接")
        .setMessage(s)
        .setNegativeButton("返回", null)
        .setPositiveButton(
            "更换电脑",
            (a, b) ->
                confirm(
                    "断开这台电脑？",
                    "下次连接时需在电脑端点「重新配对」。",
                    "断开",
                    () -> {
                      prefs.edit().clear().apply();
                      link = null;
                      recreate();
                    }))
        .show();
  }

  JSONObject state(int tab) {
    JSONObject a = agents.optJSONObject(TO[tab]);
    return a == null ? new JSONObject() : a;
  }

  void render(boolean content) {
    if (link == null || isDestroyed()) return;
    status.setText(online ? "●  已连接  ›" : "○  重连中  ›");
    status.setTextColor(online ? LIME : WARM);
    for (int i = 0; i < TO.length; i++) {
      boolean sel = i == selected;
      tabs[i].setText(LABEL[i] + (!sel && state(i).optJSONObject("question") != null ? "  ●" : ""));
      tabs[i].setBackground(bg(sel ? WHITE : 0, 15));
      tabs[i].setTextColor(sel ? INK : GREY);
    }
    boolean pc = selected == 0;
    JSONObject a = state(selected);
    JSONObject q = a.optJSONObject("question");
    String st = a.optString("status", "就绪");
    fast.setVisibility(pc ? 0 : 8);
    taskControl.setVisibility(pc ? 8 : 0);
    taskControl.setText(a.optBoolean("busy") ? "停止任务" : "新对话");
    boolean follow = pc && a.has("name");
    String dest = info.optString("target", "");
    note.setText(
        !online
            ? fault
            : follow
                ? a.optString("name") + " · " + st
                : pc ? info.optString("asr", "本机识别") : st + "  ·  " + info.optString("root", ""));
    if (q != null) {
      boolean permission = q.optString("type").equals("permission");
      ask.setText(permission ? "需要授权  ·  点击查看操作  ›" : "有问题等你回答  ·  点击回复  ›");
    }
    ask.setVisibility(q == null ? 8 : 0);
    input.setHint(
        follow
            ? "仅粘贴到 " + dest + "，请核对窗口"
            : pc ? "说话或输入文字，点箭头粘贴" : "给 " + LABEL[selected] + " 发消息…");
    JSONArray logs = a.optJSONArray("log");
    boolean blank = logs == null || logs.length() == 0;
    if (follow && content && !blank) {
      JSONObject last = logs.optJSONObject(logs.length() - 1);
      String text = last == null ? "" : last.optString("text");
      if (!text.equals(desktopNote)
          && (text.endsWith("？") || text.endsWith("?") || st.startsWith("请在电脑"))) {
        buzz(200);
        toast("桌面任务需要你确认");
      }
      desktopNote = text;
    }
    empty.setVisibility(blank ? 0 : 8);
    scroll.setVisibility(blank ? 8 : 0);
    Glyph icon = (Glyph) ((FrameLayout) ((LinearLayout) empty).getChildAt(0)).getChildAt(0);
    icon.type = pc ? "pc" : "ai";
    icon.invalidate();
    if (!online) {
      place.setText("正在连接电脑");
      sub.setText("请保持电脑端打开\n" + link.host);
    } else if (pc) {
      String s = info.optString("target", "");
      place.setText("0".equals(info.optString("hwnd")) ? s : "输入到 " + s);
      sub.setText(pcNotice.isEmpty() ? "先点电脑上的目标输入框\n手机只粘贴，不按回车" : pcNotice);
    } else {
      place.setText("交给 " + LABEL[selected]);
      sub.setText(
          acceptsImages[selected] ? "拍下报错，或说出想改的地方\n进度与回答可在电脑「手机会话」查看" : "按住说话，或输入文字\n当前服务仅接收文字");
    }
    if (content && !blank) {
      boolean end = log.getHeight() - scroll.getHeight() - scroll.getScrollY() < d(80);
      log.removeAllViews();
      for (int j = 0; j < logs.length(); j++) {
        JSONObject item = logs.optJSONObject(j);
        if (item == null) continue;
        String type = item.optString("type"), text = item.optString("text");
        boolean me = type.equals("me"), step = type.equals("step");
        TextView t =
            txt(
                (step ? "•  " : "") + text,
                step ? 13 : 15,
                step ? GREY : type.equals("error") ? 0xffad3f21 : INK,
                false);
        t.setLineSpacing(d(3), 1);
        t.setTextIsSelectable(!step);
        t.setBackground(bg(step ? 0 : me ? 0xffdcf7c3 : WHITE, 16));
        pad(t, step ? 6 : 14, step ? 4 : 12);
        LinearLayout.LayoutParams x = lp(-2, -2);
        x.gravity = me ? Gravity.END : Gravity.START;
        x.setMargins(me ? d(32) : 0, d(4), me ? 0 : d(15), d(4));
        log.addView(t, x);
      }
      if (end) scroll.post(() -> scroll.fullScroll(View.FOCUS_DOWN));
    }
  }

  void poll() {
    Link current = link;
    if (current == null) return;
    polling = true;
    String previous = rev;
    net.execute(
        () -> {
          try {
            JSONObject res = current.send("state?rev=" + previous, new byte[0]);
            main.post(
                () -> {
                  polling = false;
                  if (link != current || isDestroyed()) return;
                  info = res;
                  online = true;
                  rev = res.optString("rev", "");
                  boolean update = res.has("agents");
                  if (update) {
                    agents = res.optJSONObject("agents");
                    config(res.optJSONArray("providers"));
                    for (int i = 1; i < TO.length; i++) {
                      JSONObject q = state(i).optJSONObject("question");
                      String id =
                          q != null
                              ? q.optString("id")
                              : "可以回复".equals(state(i).optString("status"))
                                  ? state(i).optString("log").hashCode() + "#" + i
                                  : "";
                      if (!id.isEmpty() && !lastAsked.contains("|" + id + "|")) {
                        lastAsked += "|" + id + "|";
                        buzz(230);
                        toast(LABEL[i] + " 正在等你回答");
                        if (visible
                            && i == selected
                            && !asking
                            && !holding
                            && !posting
                            && q != null) question();
                      }
                    }
                  }
                  render(update);
                });
          } catch (Exception e) {
            main.post(
                () -> {
                  polling = false;
                  if (link != current || isDestroyed()) return;
                  online = false;
                  fault = err(e);
                  render(false);
                });
          }
        });
  }

  void refresh() {
    main.removeCallbacks(ticker);
    if (visible) main.post(ticker);
  }

  void manage() {
    boolean stop = state(selected).optBoolean("busy");
    confirm(
        stop ? "停止任务？" : "新建对话？",
        stop ? "将断开这次 AI 会话，已完成的文件修改会保留。" : "当前对话记录和上下文将从遥控台清除。",
        stop ? "停止" : "新建",
        () -> action(object("op", stop ? "stop" : "reset"), false));
  }

  JSONObject object(Object... fields) {
    JSONObject o = new JSONObject();
    try {
      for (int i = 0; i < fields.length; i += 2) o.put(fields[i].toString(), fields[i + 1]);
    } catch (JSONException e) {
      throw new IllegalStateException(e);
    }
    return o;
  }

  void question() {
    JSONObject q = state(selected).optJSONObject("question");
    if (q == null || asking || posting) return;
    asking = true;
    String id = q.optString("id");
    AlertDialog.Builder dialog = new AlertDialog.Builder(this);
    if ("permission".equals(q.optString("type"))) {
      dialog
          .setTitle(LABEL[selected] + " 请求授权")
          .setMessage(q.optString("title") + "\n\n" + q.optString("detail"))
          .setNeutralButton("稍后", null)
          .setNegativeButton(
              "拒绝", (a, b) -> action(object("op", "answer", "id", id, "answer", "deny"), false))
          .setPositiveButton(
              "允许一次", (a, b) -> action(object("op", "answer", "id", id, "answer", "allow"), false));
    } else {
      JSONArray items = q.optJSONArray("items");
      if (items == null || items.length() == 0) {
        asking = false;
        return;
      }
      LinearLayout fields = line(1);
      pad(fields, 22, 10);
      ArrayList<EditText> answers = new ArrayList<>();
      for (int i = 0; i < items.length(); i++) {
        JSONObject item = items.optJSONObject(i);
        gap(fields, 8);
        fields.addView(txt(item.optString("title"), 16, INK, true), lp(-1, -2));
        gap(fields, 8);
        EditText edit = new EditText(this);
        answers.add(edit);
        edit.setHint("输入回答或点选下方选项");
        edit.setTextSize(15);
        if (items.length() == 1 && input.length() > 0) edit.setText(input.getText());
        fields.addView(edit, lp(-1, -2));
        JSONArray options = item.optJSONArray("options");
        for (int j = 0; options != null && j < options.length(); j++) {
          String s = options.optString(j);
          TextView t = button(s, INK, SOFT, 14);
          t.setOnClickListener(v -> edit.setText(s));
          gap(fields, 5);
          fields.addView(t, lp(-1, -2));
        }
      }
      ScrollView sc = new ScrollView(this);
      sc.addView(fields);
      dialog
          .setTitle(LABEL[selected] + " 在等你回答")
          .setView(sc)
          .setNegativeButton("稍后", null)
          .setPositiveButton(
              "提交回答",
              (a, b) -> {
                JSONArray ar = new JSONArray();
                for (EditText e : answers) {
                  if (e.length() == 0) {
                    toast("请补全回答");
                    return;
                  }
                  ar.put(e.getText().toString());
                }
                action(object("op", "answer", "id", id, "answer", ar), false);
              });
    }
    AlertDialog dlg = dialog.create();
    dlg.setOnDismissListener(a -> asking = false);
    dlg.show();
  }

  void submit(boolean confirmed) {
    if (!online) {
      toast("电脑尚未连接");
      return;
    }
    if (posting || holding || working) return;
    if (state(selected).optJSONObject("question") != null) {
      question();
      return;
    }
    if (state(selected).optBoolean("busy")) {
      toast("请等任务完成后再发，或先停止任务");
      return;
    }
    String text = input.getText().toString().trim();
    byte[] pic = images[selected];
    if (pic == null && text.isEmpty()) {
      toast("先说话、打字或拍照");
      return;
    }
    if (pic != null && !acceptsImages[selected]) {
      toast("当前服务未启用图片，请移除图片或更换服务");
      return;
    }
    if (TO[selected].equals("ds") && pic != null && !confirmed) {
      confirm(
          "发送图片给 DeepSeek？",
          "如果 DeepSeek 不支持图片，声桥会先把图片发给 GPT，将它的文字描述和你的问题转给 DeepSeek。可能产生两次模型费用。",
          "确认发送",
          () -> submit(true));
      return;
    }
    if (selected == 0 && state(0).has("name") && !confirmed) {
      String what = pic == null ? "文字" : text.isEmpty() ? "图片" : "图片（保留文字草稿）";
      confirm(
          "粘贴到 " + info.optString("target") + "？",
          "桌面跟随只显示进度。请确认电脑焦点在正确会话，声桥会粘贴" + what + "，不会按回车。",
          "粘贴",
          () -> submit(true));
      return;
    }
    if (selected == 0 && pic != null && !text.isEmpty() && !confirmed) {
      confirm("先粘贴图片？", "保留文字草稿，图片粘贴后再点箭头输入文字。", "粘贴图片", () -> submit(true));
      return;
    }
    JSONObject data =
        object(
            "op",
            "send",
            "text",
            selected == 0 && pic != null ? "" : text,
            "hwnd",
            info.optString("hwnd"),
            "relay",
            confirmed);
    if (pic != null)
      try {
        data.put("image", Base64.encodeToString(pic, Base64.NO_WRAP));
      } catch (Exception ignored) {
        return;
      }
    action(data, true);
  }

  void action(JSONObject data, boolean sent) {
    if (!online || link == null) {
      toast("请等待电脑重连");
      return;
    }
    if (posting) return;
    int tab = selected;
    Link current = link;
    String original = input.getText().toString();
    boolean keepText = sent && tab == 0 && images[tab] != null;
    try {
      data.put("nonce", UUID.randomUUID().toString()).put("to", TO[tab]);
    } catch (JSONException ignored) {
      return;
    }
    posting = true;
    holdLabel.setText("正在发送…");
    net.execute(
        () -> {
          try {
            JSONObject result = current.post("action", data);
            main.post(
                () -> {
                  if (link != current || isDestroyed()) return;
                  posting = false;
                  holdLabel.setText("按住说话");
                  if (sent) {
                    if (!keepText && input.getText().toString().equals(original)) {
                      input.setText("");
                      root.requestFocus();
                      ((android.view.inputmethod.InputMethodManager)
                              getSystemService(INPUT_METHOD_SERVICE))
                          .hideSoftInputFromWindow(input.getWindowToken(), 0);
                    }
                    images[tab] = null;
                    showImage();
                    if (tab == 0) pcNotice = result.optString("note");
                  }
                  if (tab == 0 || !sent) toast(result.optString("note"));
                  refresh();
                });
          } catch (Exception e) {
            main.post(
                () -> {
                  posting = false;
                  holdLabel.setText("按住说话");
                  toast(err(e));
                });
          }
        });
  }

  boolean touch(View v, MotionEvent ev) {
    switch (ev.getActionMasked()) {
      case MotionEvent.ACTION_DOWN:
        if (working || posting || holding) return true;
        if (!online) {
          toast("请先连接电脑");
          return true;
        }
        if (Build.VERSION.SDK_INT >= 23
            && checkSelfPermission(Manifest.permission.RECORD_AUDIO)
                != PackageManager.PERMISSION_GRANTED) {
          requestPermissions(new String[] {Manifest.permission.RECORD_AUDIO}, VOICE);
          return true;
        }
        holding = true;
        working = true;
        cancelled = false;
        holdTarget = info.optString("hwnd");
        holdTab = selected;
        buzz(28);
        mic.type = "wave";
        voice.setBackground(bg(0xff94e042, 23));
        holdLabel.setText("松开转写 · 上滑取消");
        net.execute(this::record);
        return true;
      case MotionEvent.ACTION_MOVE:
        if (holding) {
          cancelled = ev.getY() < -d(38);
          voice.setBackground(bg(cancelled ? WARM : 0xff94e042, 23));
          holdLabel.setText(cancelled ? "松开取消" : "松开转写 · 上滑取消");
        }
        return true;
      case MotionEvent.ACTION_CANCEL:
        if (holding) cancelled = true;
      case MotionEvent.ACTION_UP:
        if (holding) {
          holding = false;
          holdLabel.setText(cancelled ? "已取消" : "正在转写…");
        }
        return true;
    }
    return true;
  }

  void record() {
    AudioRecord rec = null;
    ByteArrayOutputStream out = new ByteArrayOutputStream();
    try {
      int rate = 16000, chan = AudioFormat.CHANNEL_IN_MONO, format = AudioFormat.ENCODING_PCM_16BIT;
      outer:
      for (int candidate : new int[] {16000, 48000, 44100, 8000}) {
        int min = AudioRecord.getMinBufferSize(candidate, chan, format);
        if (min <= 0) continue;
        for (int source :
            new int[] {
              MediaRecorder.AudioSource.VOICE_RECOGNITION, MediaRecorder.AudioSource.MIC
            }) {
          try {
            rec = new AudioRecord(source, candidate, chan, format, Math.max(6400, min * 2));
            if (rec.getState() == AudioRecord.STATE_INITIALIZED) {
              rec.startRecording();
              if (rec.getRecordingState() == AudioRecord.RECORDSTATE_RECORDING) {
                micRate = rate = candidate;
                break outer;
              }
            }
          } catch (Exception ignored) {
          }
          if (rec != null) {
            rec.release();
            rec = null;
          }
        }
      }
      if (rec == null) throw new IOException("无法使用麦克风");
      byte[] chunk = new byte[rate / 10];
      int count = 0;
      while (holding && out.size() < rate * 2 * 45) {
        int n = rec.read(chunk, 0, chunk.length);
        if (n <= 0) throw new IOException("录音已中断");
        out.write(chunk, 0, n);
        if (count++ % 2 == 0) {
          int max = 0;
          for (int i = 0; i + 1 < n; i += 2)
            max = Math.max(max, Math.abs((short) ((chunk[i + 1] << 8) | (chunk[i] & 255))));
          final int level = Math.min(32, 3 + max / 420);
          final int seconds = out.size() / (rate * 2);
          main.post(
              () -> {
                mic.level = level;
                mic.invalidate();
                if (holding && !cancelled && seconds >= 35)
                  holdLabel.setText("剩余 " + (45 - seconds) + " 秒");
              });
        }
      }
      rec.stop();
    } catch (Exception e) {
      main.post(() -> finishVoice(null, "录音失败，请检查麦克风权限"));
      return;
    } finally {
      if (rec != null) rec.release();
    }
    holding = false;
    if (cancelled) {
      main.post(() -> finishVoice(null, null));
      return;
    }
    if (out.size() < micRate * 2 / 5) {
      main.post(() -> finishVoice(null, "请按住说话再松手"));
      return;
    }
    Link current = link;
    try {
      String text = current.send("voice?rate=" + micRate, out.toByteArray()).getString("text");
      main.post(
          () -> {
            if (current == link) finishVoice(text, null);
          });
    } catch (Exception e) {
      main.post(() -> finishVoice(null, err(e)));
    }
  }

  void finishVoice(String text, String error) {
    if (isDestroyed()) return;
    holding = working = false;
    voice.setBackground(bg(LIME, 23));
    mic.type = "mic";
    mic.level = 0;
    mic.invalidate();
    holdLabel.setText("按住说话");
    if (error != null) toast(error);
    if (text != null && !text.isEmpty()) {
      boolean automatic =
          visible
              && selected == 0
              && holdTab == 0
              && quick
              && input.length() == 0
              && images[0] == null
              && holdTarget.equals(info.optString("hwnd"));
      if (input.length() > 0) input.append(" ");
      input.append(text);
      input.setSelection(input.length());
      if (automatic) submit(false);
    }
  }

  void showImage() {
    byte[] bytes = images[selected];
    attachment.setVisibility(bytes == null ? 8 : 0);
    if (bytes == null) {
      thumbnail.setImageDrawable(null);
      return;
    }
    BitmapFactory.Options opts = new BitmapFactory.Options();
    opts.inSampleSize = 4;
    thumbnail.setImageBitmap(BitmapFactory.decodeByteArray(bytes, 0, bytes.length, opts));
    thumbTitle.setText(selected == 0 ? "点图预览 · 粘贴图片" : "点图预览 · 待发送");
  }

  void preview() {
    byte[] bytes = images[selected];
    if (bytes == null) return;
    ImageView pic = new ImageView(this);
    pic.setAdjustViewBounds(true);
    pic.setImageBitmap(BitmapFactory.decodeByteArray(bytes, 0, bytes.length));
    new AlertDialog.Builder(this).setView(pic).setPositiveButton("返回", null).show();
  }

  void camera(int request) {
    if (!getPackageManager().hasSystemFeature(PackageManager.FEATURE_CAMERA_ANY)) {
      pick(request == SCAN ? READ : PICK);
      return;
    }
    if (Build.VERSION.SDK_INT >= 23
        && checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED)
      requestPermissions(new String[] {Manifest.permission.CAMERA}, request);
    else
      startActivityForResult(
          new Intent(this, Lens.class).putExtra("scan", request == SCAN), request);
  }

  void pick(int request) {
    try {
      startActivityForResult(
          new Intent(Intent.ACTION_OPEN_DOCUMENT)
              .setType("image/*")
              .addCategory(Intent.CATEGORY_OPENABLE),
          request);
    } catch (Exception e) {
      toast("找不到系统图片选择器");
    }
  }

  @Override
  public void onRequestPermissionsResult(int request, String[] permissions, int[] results) {
    if (results.length == 0 || results[0] != PackageManager.PERMISSION_GRANTED) {
      toast("请在系统设置中允许所需权限");
      return;
    }
    if (request == VOICE) toast("已允许，请重新按住说话");
    else camera(request);
  }

  void pair(String code) {
    if (working) return;
    working = true;
    status.setText("配对中…");
    net.execute(
        () -> {
          try {
            Link p = Link.pair(code, prefs);
            main.post(
                () -> {
                  if (isDestroyed()) return;
                  link = p;
                  working = false;
                  home();
                  buzz(60);
                  refresh();
                });
          } catch (Exception e) {
            main.post(
                () -> {
                  working = false;
                  status.setText("VibeLink");
                  toast(err(e));
                });
          }
        });
  }

  @Override
  protected void onActivityResult(int request, int result, Intent intent) {
    super.onActivityResult(request, result, intent);
    if (result != RESULT_OK) return;
    if (request == SCAN) {
      if (intent != null) pair(intent.getStringExtra("code"));
      return;
    }
    final String imageTab = TO[selected];
    net.execute(
        () -> {
          try {
            byte[] raw;
            try (InputStream in =
                request == SHOT
                    ? openFileInput("capture.jpg")
                    : getContentResolver().openInputStream(intent.getData())) {
              ByteArrayOutputStream resultBytes = new ByteArrayOutputStream();
              int n;
              byte[] buf = new byte[8192];
              while ((n = in.read(buf)) != -1) {
                resultBytes.write(buf, 0, n);
                if (resultBytes.size() > 16000000) throw new IOException("图片请小于 16 MB");
              }
              raw = resultBytes.toByteArray();
            } finally {
              if (request == SHOT) deleteFile("capture.jpg");
            }
            if (request == READ) {
              Bitmap b = Lens.limited(raw);
              int w = b.getWidth(), h = b.getHeight();
              int[] px = new int[w * h];
              b.getPixels(px, 0, w, 0, 0, w, h);
              b.recycle();
              String code = Lens.decode(new RGBLuminanceSource(w, h, px));
              main.post(() -> pair(code));
              return;
            }
            int rotation = 0;
            if (request == PICK && Build.VERSION.SDK_INT >= 24)
              try {
                ExifInterface ex = new ExifInterface(new ByteArrayInputStream(raw));
                int o = ex.getAttributeInt(ExifInterface.TAG_ORIENTATION, 1);
                rotation = o == 6 ? 90 : o == 8 ? 270 : o == 3 ? 180 : 0;
              } catch (Exception ignored) {
              }
            byte[] jpeg = request == SHOT ? raw : Lens.compress(raw, rotation);
            main.post(
                () -> {
                  int index = Arrays.asList(TO).indexOf(imageTab);
                  if (index >= 0 && !isDestroyed()) {
                    images[index] = jpeg;
                    showImage();
                  }
                });
          } catch (Exception e) {
            main.post(() -> toast(request == READ ? "未识别配对码，请选右侧二维码" : err(e)));
          }
        });
  }
}
