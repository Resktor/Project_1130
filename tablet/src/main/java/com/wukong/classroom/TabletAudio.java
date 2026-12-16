package com.wukong.classroom;

import android.content.Context;
import android.media.*;
import java.io.*;
import java.util.concurrent.*;

public final class TabletAudio {
    static Context context;
    static AudioDeviceInfo output(){
        AudioManager manager=(AudioManager) context.getSystemService(Context.AUDIO_SERVICE);
        for(AudioDeviceInfo d:manager.getDevices(AudioManager.GET_DEVICES_OUTPUTS)){
            if(d.getType()==AudioDeviceInfo.TYPE_BLUETOOTH_A2DP || d.getType()==AudioDeviceInfo.TYPE_BLE_HEADSET)return d;
        }
        return null;
    }
    public static int deviceId(){
        AudioDeviceInfo d=output();
        return d==null?-1:d.getId();
    }
    public static boolean play(String path,int id,int volume)throws Exception{
        AudioDeviceInfo d=output();
        if(d==null||id!=d.getId())return false;
        MediaPlayer player=new MediaPlayer();
        try{
            player.setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build());
            player.setDataSource(path);
            if(!player.setPreferredDevice(d))return false;
            player.setVolume(0,0);
            player.prepare();
            player.start();
            for(int n=0;n<20&&player.getRoutedDevice()==null;n++)Thread.sleep(10);
            boolean started=false;
            long end=android.os.SystemClock.elapsedRealtime()+50000;
            while(player.isPlaying()){
                AudioDeviceInfo route=player.getRoutedDevice();
                if(route==null||route.getId()!=id||android.os.SystemClock.elapsedRealtime()>end)return false;
                if(!started){player.setVolume(volume/100f,volume/100f);started=true;}
                Thread.sleep(20);
            }
            return started;
        }finally{player.release();}
    }
}
