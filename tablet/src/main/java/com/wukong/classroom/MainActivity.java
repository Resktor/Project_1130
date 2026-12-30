package com.wukong.classroom;
import android.app.Activity;
import android.os.Bundle;
import android.webkit.*;
import android.widget.TextView;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import java.io.*;

public class MainActivity extends Activity {
    static final String URL="http://127.0.0.1:8000/";
    static String token;
    WebView view;
    private synchronized static String boot(Activity activity) throws Exception {
        if(token!=null)return token;
        if(!Python.isStarted())Python.start(new AndroidPlatform(activity.getApplicationContext()));
        File zip=new File(activity.getCacheDir(),"course.zip");
        try(InputStream in=activity.getAssets().open("course.zip");OutputStream out=new FileOutputStream(zip)){
            byte[] buf=new byte[65536];int n;
            while((n=in.read(buf))!=-1)out.write(buf,0,n);
        }
        token=Python.getInstance().getModule("tablet_agent").callAttr("start",
            activity.getFilesDir().getAbsolutePath(),zip.getAbsolutePath()).toString();
        zip.delete();
        return token;
    }
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        TabletAudio.context=getApplicationContext();
        TextView message=new TextView(this);message.setGravity(17);message.setTextSize(20);
        message.setText("悟空伴写 · 正在启动平板上的写作课堂…");setContentView(message);
        new Thread(()->{
            try{
                String key=boot(this);
                runOnUiThread(()->{
                    if(isDestroyed()||isFinishing())return;
                    view=new WebView(this);
                    LessonKeyboard.attach(view, URL);
                    view.getSettings().setJavaScriptEnabled(true);
                    view.getSettings().setDomStorageEnabled(true);
                    view.getSettings().setAllowFileAccess(false);
                    view.getSettings().setAllowContentAccess(false);
                    view.setWebChromeClient(new WebChromeClient());
                    view.setWebViewClient(new WebViewClient(){
                        @Override public boolean shouldOverrideUrlLoading(WebView w,WebResourceRequest r){
                            return !r.getUrl().toString().startsWith(URL);
                        }
                    });
                    CookieManager.getInstance().setCookie(URL,"wk="+key+"; Path=/; HttpOnly; SameSite=Strict",ok->{
                        if(!ok){message.setText("无法建立本地会话");return;}
                        setContentView(view);view.loadUrl(URL);
                    });
                });
            }catch(Exception e){
                android.util.Log.e("WritingAgent","Startup",e);
                runOnUiThread(()->message.setText("课堂启动失败，请检查设备空间和本机端口 8000。"));
            }
        }).start();
    }
    @Override public void onDestroy(){if(view!=null)view.destroy();super.onDestroy();}
}
