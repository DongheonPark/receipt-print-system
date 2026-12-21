package app.homehub.launcher;

import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.drawable.Drawable;
import android.os.Bundle;
import android.provider.Settings;
import android.util.Base64;
import android.view.ViewGroup;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;

/**
 * 홈 허브: 홈 화면(런처) 겸 메뉴 앱.
 * 메인 화면은 assets/home/index.html 이고, 전표 작성은 라즈베리파이 서버 화면을 같은 창에 띄운다.
 */
public class MainActivity extends Activity {
    private static final String HOME_URL = "file:///android_asset/home/index.html";
    private static final String DEFAULT_SERVER = "http://192.168.0.10:8080";

    private WebView web;
    private SharedPreferences prefs;
    private volatile String currentUrl = "";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = getSharedPreferences("homehub", MODE_PRIVATE);

        web = new WebView(this);
        web.setLayoutParams(new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        web.setBackgroundColor(0xFF0F1115);
        setContentView(web);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        s.setCacheMode(WebSettings.LOAD_DEFAULT);

        web.addJavascriptInterface(new Bridge(), "Android");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageStarted(WebView view, String url, android.graphics.Bitmap favicon) {
                currentUrl = url == null ? "" : url;
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) {
                    // 서버에 연결하지 못하면 메인 화면의 "연결 실패" 안내로 돌아간다.
                    view.loadUrl(HOME_URL + "#offline");
                }
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                String url = request.getUrl().toString();
                // 전표 작성 화면의 "← 홈" 버튼(homehub://home)은 메인 화면으로 돌아간다.
                if (url.startsWith("homehub://home")) {
                    loadHome();
                    return true;
                }
                // 서버 주소와 앱 내부 화면만 이 창에서 연다. 그 외 링크는 막는다.
                return !(url.startsWith("file:///android_asset/") || url.startsWith(serverUrl()));
            }
        });

        loadHome();
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        // 홈 버튼을 누르면 항상 메인 화면으로 돌아온다.
        if (Intent.ACTION_MAIN.equals(intent.getAction()) && intent.hasCategory(Intent.CATEGORY_HOME)) {
            loadHome();
        }
    }

    @Override
    public void onBackPressed() {
        // 런처는 종료되지 않는다. 서버 화면에서는 메인으로, 메인에서는 아무 동작 없음.
        if (!currentUrl.startsWith("file:///android_asset/")) {
            loadHome();
        } else {
            web.evaluateJavascript("window.onNativeBack && window.onNativeBack()", null);
        }
    }

    private void loadHome() {
        web.loadUrl(HOME_URL);
    }

    private String serverUrl() {
        String u = prefs.getString("server", DEFAULT_SERVER);
        while (u.endsWith("/")) u = u.substring(0, u.length() - 1);
        return u;
    }

    private boolean fromLocalPage() {
        return currentUrl.startsWith("file:///android_asset/");
    }

    /** 메인 화면(HTML)에서 부르는 기능들. 앱 내부 화면에서 온 호출만 처리한다. */
    private class Bridge {
        @JavascriptInterface
        public String getServerUrl() {
            return fromLocalPage() ? serverUrl() : "";
        }

        @JavascriptInterface
        public void setServerUrl(String url) {
            if (!fromLocalPage() || url == null) return;
            String u = url.trim();
            if (!u.startsWith("http://") && !u.startsWith("https://")) u = "http://" + u;
            prefs.edit().putString("server", u).apply();
        }

        @JavascriptInterface
        public void openReceipt() {
            if (!fromLocalPage()) return;
            runOnUiThread(() -> web.loadUrl(serverUrl() + "/"));
        }

        /** 서버의 특정 경로(예: /?reprint=2026-12-10)를 연다. */
        @JavascriptInterface
        public void openServerPath(final String path) {
            if (!fromLocalPage() || path == null || !path.startsWith("/")) return;
            runOnUiThread(() -> web.loadUrl(serverUrl() + path));
        }

        @JavascriptInterface
        public void openAndroidSettings() {
            if (!fromLocalPage()) return;
            runOnUiThread(() -> startActivity(new Intent(Settings.ACTION_SETTINGS)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)));
        }

        @JavascriptInterface
        public void openCalendar() {
            if (!fromLocalPage()) return;
            runOnUiThread(() -> {
                try {
                    Intent i = Intent.makeMainSelectorActivity(Intent.ACTION_MAIN, Intent.CATEGORY_APP_CALENDAR);
                    i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    startActivity(i);
                } catch (Exception e) {
                    web.evaluateJavascript("window.onNoCalendar&&window.onNoCalendar()", null);
                }
            });
        }

        @JavascriptInterface
        public void launchApp(String pkg) {
            if (!fromLocalPage() || pkg == null) return;
            runOnUiThread(() -> {
                Intent i = getPackageManager().getLaunchIntentForPackage(pkg);
                if (i != null) startActivity(i);
            });
        }

        /** 설치된 앱 목록(아이콘 포함)을 JSON 문자열로 돌려준다. */
        @JavascriptInterface
        public String getApps() {
            if (!fromLocalPage()) return "[]";
            try {
                PackageManager pm = getPackageManager();
                Intent q = new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER);
                List<ResolveInfo> list = pm.queryIntentActivities(q, 0);
                final List<String[]> rows = new ArrayList<>();
                for (ResolveInfo ri : list) {
                    String pkg = ri.activityInfo.packageName;
                    if (pkg.equals(getPackageName())) continue;
                    rows.add(new String[]{String.valueOf(ri.loadLabel(pm)), pkg, iconBase64(ri.loadIcon(pm))});
                }
                Collections.sort(rows, new Comparator<String[]>() {
                    @Override
                    public int compare(String[] a, String[] b) {
                        return a[0].compareToIgnoreCase(b[0]);
                    }
                });
                JSONArray out = new JSONArray();
                for (String[] r : rows) {
                    out.put(new JSONObject().put("label", r[0]).put("pkg", r[1]).put("icon", r[2]));
                }
                return out.toString();
            } catch (Exception e) {
                return "[]";
            }
        }

        /** 서버의 GET API 를 대신 불러 결과를 window.__http(id, status, body) 로 전달한다. */
        @JavascriptInterface
        public void httpGet(final String id, final String path) {
            if (!fromLocalPage() || path == null || !path.startsWith("/")) return;
            final String target = serverUrl() + path;
            new Thread(new Runnable() {
                @Override
                public void run() {
                    int status = 0;
                    String body = "";
                    try {
                        HttpURLConnection c = (HttpURLConnection) new URL(target).openConnection();
                        c.setConnectTimeout(4000);
                        c.setReadTimeout(8000);
                        status = c.getResponseCode();
                        InputStream in = status >= 400 ? c.getErrorStream() : c.getInputStream();
                        if (in != null) {
                            ByteArrayOutputStream buf = new ByteArrayOutputStream();
                            byte[] chunk = new byte[4096];
                            int n;
                            while ((n = in.read(chunk)) > 0) buf.write(chunk, 0, n);
                            body = buf.toString("UTF-8");
                        }
                        c.disconnect();
                    } catch (Exception e) {
                        status = 0;
                        body = String.valueOf(e.getMessage());
                    }
                    final String js = "window.__http && window.__http(" + JSONObject.quote(id) + ","
                            + status + "," + JSONObject.quote(body) + ")";
                    runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            web.evaluateJavascript(js, null);
                        }
                    });
                }
            }).start();
        }
    }

    private static String iconBase64(Drawable d) {
        int size = 96;
        Bitmap bmp = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(bmp);
        d.setBounds(0, 0, size, size);
        d.draw(canvas);
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        bmp.compress(Bitmap.CompressFormat.PNG, 100, out);
        return "data:image/png;base64," + Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP);
    }
}
