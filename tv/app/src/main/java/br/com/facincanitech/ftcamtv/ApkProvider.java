package br.com.facincanitech.ftcamtv;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;

import java.io.File;
import java.io.FileNotFoundException;

/**
 * Entrega o APK baixado pro instalador do Android (7+ não aceita mais caminho de arquivo).
 * Só serve aquele arquivo, só pra leitura, e só pra quem o app deu permissão na hora de instalar.
 */
public class ApkProvider extends ContentProvider {

    static Uri uri(Context c) {
        return Uri.parse("content://" + c.getPackageName() + ".atualizacao/" + Atualizacao.ARQUIVO);
    }

    @Override public boolean onCreate() { return true; }

    @Override public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        if (!Atualizacao.ARQUIVO.equals(uri.getLastPathSegment()) || !"r".equals(mode)) throw new FileNotFoundException();
        File f = Atualizacao.arquivo(getContext());
        return ParcelFileDescriptor.open(f, ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override public String getType(Uri uri) { return "application/vnd.android.package-archive"; }

    @Override public Cursor query(Uri uri, String[] p, String s, String[] a, String o) {
        File f = Atualizacao.arquivo(getContext());
        MatrixCursor c = new MatrixCursor(new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE});
        c.addRow(new Object[]{Atualizacao.ARQUIVO, f.length()});
        return c;
    }

    @Override public Uri insert(Uri uri, ContentValues v) { return null; }
    @Override public int delete(Uri uri, String s, String[] a) { return 0; }
    @Override public int update(Uri uri, ContentValues v, String s, String[] a) { return 0; }
}
