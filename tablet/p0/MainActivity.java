package com.wukong.classroom.p0main;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.ActivityInfo;
import android.os.Bundle;
import android.view.WindowManager;
import android.webkit.*;
import android.widget.TextView;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import java.io.*;

public class MainActivity extends Activity {
    final static String URL="http://127.0.0.1:5173/";
    static String cookie;
    private WebView view;
    private boolean visible;
    private void updateVisibility(boolean active) {
        visible = active;
        if (view != null && cookie != null)
            Python.getInstance().getModule("runner").callAttr("visibility", active);
    }
    @Override protected void onResume(){super.onResume();updateVisibility(true);}
    @Override protected void onPause(){updateVisibility(false);super.onPause();}
    private synchronized String boot() throws Exception {
        if (cookie!=null) return cookie;
        if (!Python.isStarted()) Python.start(new AndroidPlatform(getApplicationContext()));
        File course=new File(getCacheDir(),"course.zip");
        try (InputStream src=getAssets().open("course.zip"); FileOutputStream dst=new FileOutputStream(course)) {
            byte[] buf=new byte[65536]; int n;
            while ((n=src.read(buf))!=-1) dst.write(buf,0,n);
        }
        cookie=Python.getInstance().getModule("runner").callAttr("boot",
                 getFilesDir().getAbsolutePath(),course.getAbsolutePath()).toString();
        course.delete();
        return cookie;
    }
    private void orientation(Intent intent){
        String value=intent.getStringExtra("test_rotation");
        if("portrait".equals(value))setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_PORTRAIT);
        if("landscape".equals(value))setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE);
        if("auto".equals(value))setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED);
    }
    @Override protected void onNewIntent(Intent intent){super.onNewIntent(intent);orientation(intent);}
    @Override protected void onCreate(Bundle state){
        super.onCreate(state);orientation(getIntent());
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        TextView status=new TextView(this);
        status.setGravity(17);status.setTextSize(21);
        status.setText("悟空英语课堂 · P0 独立测试版\n正在本机加载离线教材…");setContentView(status);
        new Thread(()->{
            try{
                final String key=boot();
                runOnUiThread(()->{
                    if(isFinishing()||isDestroyed())return;
                    WebView.setWebContentsDebuggingEnabled(true);
                    view=new WebView(this); com.wukong.classroom.LessonKeyboard.attach(view, URL);
                    view.getSettings().setJavaScriptEnabled(true);
                    view.getSettings().setDomStorageEnabled(true);
                    view.getSettings().setAllowFileAccess(false);
                    view.getSettings().setAllowContentAccess(false);
                    view.setWebViewClient(new WebViewClient(){
                        public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest r){
                            if (r.isForMainFrame() && "GET".equals(r.getMethod())
                                && (URL+"open-original-classroom").equals(r.getUrl().toString())) {
                                v.loadUrl(URL+"?unit=unit-3");
                                return true;
                            }
                            return !r.getUrl().toString().startsWith(URL);
                        }
                        public WebResourceResponse shouldInterceptRequest(WebView v,WebResourceRequest r){
                            if(r.getUrl().toString().startsWith(URL))return null;
                            return new WebResourceResponse("text/plain","UTF-8",new ByteArrayInputStream(new byte[0]));
                        }
                    });
                    view.setWebChromeClient(new WebChromeClient());
                    CookieManager.getInstance().setCookie(URL,"p0_local="+key+"; Path=/; HttpOnly; SameSite=Strict",ok->{
                        if(!ok){status.setText("本地会话启动失败");return;}
                        setContentView(view);updateVisibility(visible);view.loadUrl(URL);
                    });
                });
            }catch(Exception error){
                android.util.Log.e("TabletP0","Startup",error);
                runOnUiThread(()->status.setText("本地测试课堂启动失败"));
            }
        }).start();
    }
    @Override protected void onDestroy(){if(view!=null)view.destroy();super.onDestroy();}
}
