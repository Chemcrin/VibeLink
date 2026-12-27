package cn.vibelink.community;

import android.content.Context;
import android.graphics.*;
import android.view.View;

final class Glyph extends View {
  String type;
  int color;
  int level = 0;

  Glyph(Context ctx, String type, int color) {
    super(ctx);
    this.type = type;
    this.color = color;
  }

  @Override
  protected void onDraw(Canvas c) {
    float a = Math.min(getWidth(), getHeight()) / 48f;
    c.translate((getWidth() - 48 * a) / 2f, (getHeight() - 48 * a) / 2f);
    c.scale(a, a);
    Paint p = new Paint(1);
    p.setStyle(Paint.Style.STROKE);
    p.setStrokeCap(Paint.Cap.ROUND);
    p.setStrokeJoin(Paint.Join.ROUND);
    p.setStrokeWidth(3.1f);
    p.setColor(color);
    switch (type) {
      case "mic":
        c.drawRoundRect(17, 4, 31, 30, 7, 7, p);
        c.drawArc(10, 10, 38, 37, 0, 180, false, p);
        c.drawLine(24, 37, 24, 44, p);
        c.drawLine(18, 44, 30, 44, p);
        break;
      case "camera":
        Path path = new Path();
        path.moveTo(9, 14);
        path.lineTo(15, 14);
        path.lineTo(19, 8);
        path.lineTo(29, 8);
        path.lineTo(33, 14);
        path.lineTo(39, 14);
        path.quadTo(44, 14, 44, 19);
        path.lineTo(44, 35);
        path.quadTo(44, 40, 39, 40);
        path.lineTo(9, 40);
        path.quadTo(4, 40, 4, 35);
        path.lineTo(4, 19);
        path.quadTo(4, 14, 9, 14);
        c.drawPath(path, p);
        c.drawCircle(24, 26, 8, p);
        break;
      case "send":
        p.setStrokeWidth(4);
        c.drawLine(24, 39, 24, 9, p);
        c.drawLine(10, 23, 24, 9, p);
        c.drawLine(38, 23, 24, 9, p);
        break;
      case "pc":
        c.drawRoundRect(3, 5, 45, 35, 4, 4, p);
        c.drawLine(24, 35, 24, 43, p);
        c.drawLine(16, 43, 32, 43, p);
        p.setStrokeWidth(2.7f);
        for (int i = 0; i < 5; i++) {
          float h = new float[] {2, 5, 9, 4, 2}[i];
          c.drawLine(14 + i * 5, 20 - h, 14 + i * 5, 20 + h, p);
        }
        break;
      case "ai":
        Path star = new Path();
        star.moveTo(22, 6);
        star.quadTo(23, 23, 40, 24);
        star.quadTo(23, 25, 22, 42);
        star.quadTo(21, 25, 4, 24);
        star.quadTo(21, 23, 22, 6);
        c.drawPath(star, p);
        c.drawLine(37, 3, 37, 13, p);
        c.drawLine(32, 8, 42, 8, p);
        break;
      case "scan":
        for (int i : new int[] {-1, 1})
          for (int j : new int[] {-1, 1}) {
            c.drawLine(24 + i * 18, 24 + j * 18, 24 + i * 8, 24 + j * 18, p);
            c.drawLine(24 + i * 18, 24 + j * 18, 24 + i * 18, 24 + j * 8, p);
          }
        c.drawLine(11, 24, 37, 24, p);
        break;
      case "wave":
        p.setStrokeWidth(5.4f);
        for (int i = 0; i < 5; i++) {
          float h = new float[] {5, 12, 19, 9, 5}[i];
          if (level > 0) h = Math.min(21, 3 + Math.abs((float) Math.sin(i + level * 0.07)) * level);
          c.drawLine(6 + 9 * i, 24 - h, 6 + 9 * i, 24 + h, p);
        }
        break;
    }
  }
}
