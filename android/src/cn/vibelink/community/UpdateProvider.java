package cn.vibelink.community;

import android.content.*;
import android.database.*;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.*;

public final class UpdateProvider extends ContentProvider {
  static final Uri URI = Uri.parse("content://cn.vibelink.community.update/VibeLink.apk");

  static File apk(Context c) {
    return new File(c.getCacheDir(), "VibeLink.apk");
  }

  public boolean onCreate() {
    return true;
  }

  public String getType(Uri uri) {
    return "application/vnd.android.package-archive";
  }

  public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
    if (!URI.equals(uri) || !"r".equals(mode)) throw new FileNotFoundException();
    return ParcelFileDescriptor.open(apk(getContext()), ParcelFileDescriptor.MODE_READ_ONLY);
  }

  public Cursor query(Uri uri, String[] columns, String selection, String[] args, String sort) {
    if (!URI.equals(uri)) return null;
    if (columns == null) columns = new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE};
    MatrixCursor cursor = new MatrixCursor(columns);
    MatrixCursor.RowBuilder row = cursor.newRow();
    for (String column : columns) {
      if (OpenableColumns.DISPLAY_NAME.equals(column)) row.add("VibeLink.apk");
      else if (OpenableColumns.SIZE.equals(column)) row.add(apk(getContext()).length());
      else row.add(null);
    }
    return cursor;
  }

  public Uri insert(Uri u, ContentValues v) { throw new UnsupportedOperationException(); }
  public int update(Uri u, ContentValues v, String s, String[] a) { throw new UnsupportedOperationException(); }
  public int delete(Uri u, String s, String[] a) { throw new UnsupportedOperationException(); }
}
