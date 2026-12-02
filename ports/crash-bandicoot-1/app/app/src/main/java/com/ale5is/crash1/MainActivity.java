package com.ale5is.crash1;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.hardware.input.InputManager;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioTrack;
import android.net.Uri;
import android.os.Bundle;
import android.view.InputDevice;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.opengl.GLSurfaceView;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.util.HashSet;
import java.util.Set;
import javax.microedition.khronos.egl.EGLConfig;
import javax.microedition.khronos.opengles.GL10;

public final class MainActivity extends Activity implements InputManager.InputDeviceListener {
    private static final int PICK_GAME = 41, PICK_BIOS = 42, PICK_GAME_FOLDER = 43;
    private static final int CROSS=8, CIRCLE=0, TRIANGLE=1, SQUARE=9;
    private FrameLayout root;
    private TouchOverlayView touch;
    private TextView status;
    private AudioTrack audio;
    private InputManager inputManager;
    private final Set<Integer> pads = new HashSet<>();
    private boolean hasTouch;
    private volatile boolean loaded;
    private File currentGame;
    private GLSurfaceView surface;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().getDecorView().setSystemUiVisibility(5894 | 1024 | 512);
        hasTouch = getPackageManager().hasSystemFeature(PackageManager.FEATURE_TOUCHSCREEN);
        inputManager = (InputManager)getSystemService(Context.INPUT_SERVICE);
        root = new FrameLayout(this);
        surface = new GLSurfaceView(this);
        surface.setEGLContextClientVersion(2);
        surface.setFocusable(false);
        surface.setFocusableInTouchMode(false);
        surface.setRenderer(new GLSurfaceView.Renderer() {
            public void onSurfaceCreated(GL10 gl, EGLConfig config) {
                NativeCore.initGraphics(surface.getWidth(), surface.getHeight());
            }
            public void onSurfaceChanged(GL10 gl, int w, int h) { NativeCore.initGraphics(w,h); }
            public void onDrawFrame(GL10 gl) {
                if (loaded) NativeCore.renderFrame(surface.getWidth(), surface.getHeight());
            }
        });
        surface.setRenderMode(GLSurfaceView.RENDERMODE_CONTINUOUSLY);
        root.addView(surface, new FrameLayout.LayoutParams(-1,-1));
        touch = new TouchOverlayView(this);
        root.addView(touch, new FrameLayout.LayoutParams(-1,-1));
        LinearLayout top = new LinearLayout(this);
        top.setOrientation(LinearLayout.HORIZONTAL);
        Button menu = new Button(this); menu.setText("MENU"); menu.setOnClickListener(v -> showMenu());
        status = new TextView(this); status.setTextColor(Color.WHITE); status.setText("Seleccioná tu imagen de PS1");
        top.addView(menu); top.addView(status);
        FrameLayout.LayoutParams topParams = new FrameLayout.LayoutParams(-2,-2, android.view.Gravity.TOP|android.view.Gravity.CENTER_HORIZONTAL);
        root.addView(top, topParams);
        setContentView(root);
        menu.setFocusableInTouchMode(true);
        menu.requestFocus();
        audio = new AudioTrack(AudioManager.STREAM_MUSIC, 44100, AudioFormat.CHANNEL_OUT_STEREO,
                AudioFormat.ENCODING_PCM_16BIT, 16384, AudioTrack.MODE_STREAM);
        audio.play();
        NativeCore.setActivity(this);
        inputManager.registerInputDeviceListener(this, null);
        rescanPads();
        applyTouchPolicy();
        String saved = getPreferences(MODE_PRIVATE).getString("game_file", "");
        File game = saved.isEmpty() ? null : new File(getFilesDir(), "game/" + saved);
        if (game != null && game.isFile()) startGame(game);
    }

    private void showMenu() {
        String[] items = {"Cargar imagen BIN/IMG/ISO/CHD/PBP", "Importar carpeta CUE multi-pista", "Importar BIOS (opcional)", "Guardar estado", "Cargar estado", "Reiniciar juego", "Cerrar"};
        new AlertDialog.Builder(this).setTitle("Crash Bandicoot").setItems(items,(d,which)->{
            if(which==0) pickGame();
            else if(which==1) pickGameFolder();
            else if(which==2) pickBios();
            else if(which==3) saveState();
            else if(which==4) loadState();
            else if(which==5 && currentGame!=null) startGame(currentGame);
            else if(which==6) finish();
        }).show();
    }

    private void persistReadPermission(Uri uri) {
        try { persistReadPermission(uri); }
        catch(SecurityException ignored) { /* The file is copied immediately; a persistent grant is optional. */ }
    }

    private void pickGameFolder() {
        Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
        startActivityForResult(i,PICK_GAME_FOLDER);
    }

    private void importCueFolder(Uri treeUri) {
        android.database.Cursor cursor=null;
        try {
            persistReadPermission(treeUri);
            String treeId=android.provider.DocumentsContract.getTreeDocumentId(treeUri);
            Uri children=android.provider.DocumentsContract.buildChildDocumentsUriUsingTree(treeUri,treeId);
            cursor=getContentResolver().query(children,
                new String[]{android.provider.DocumentsContract.Document.COLUMN_DOCUMENT_ID,
                    android.provider.DocumentsContract.Document.COLUMN_DISPLAY_NAME,
                    android.provider.DocumentsContract.Document.COLUMN_MIME_TYPE},null,null,null);
            if(cursor==null) throw new IllegalStateException("No se pudo leer la carpeta");
            File dir=new File(getFilesDir(),"game"); dir.mkdirs();
            String cueName=null;
            while(cursor.moveToNext()) {
                String id=cursor.getString(0), name=cursor.getString(1), mime=cursor.getString(2);
                if(android.provider.DocumentsContract.Document.MIME_TYPE_DIR.equals(mime) || name==null) continue;
                String safe=new File(name).getName();
                String lower=safe.toLowerCase(java.util.Locale.ROOT);
                if(!(lower.endsWith(".cue")||lower.endsWith(".bin")||lower.endsWith(".img")||
                     lower.endsWith(".iso")||lower.endsWith(".wav")||lower.endsWith(".sub"))) continue;
                Uri child=android.provider.DocumentsContract.buildDocumentUriUsingTree(treeUri,id);
                try(InputStream in=getContentResolver().openInputStream(child);
                    FileOutputStream out=new FileOutputStream(new File(dir,safe))) {
                    byte[] b=new byte[32768]; int n; while((n=in.read(b))>0) out.write(b,0,n);
                }
                if(lower.endsWith(".cue")) cueName=safe;
            }
            if(cueName==null) { status.setText("La carpeta no contiene un archivo CUE."); return; }
            getPreferences(MODE_PRIVATE).edit().putString("game_file",cueName).apply();
            startGame(new File(dir,cueName));
        } catch(Exception e) { status.setText("No se pudo importar la carpeta CUE: "+e.getMessage()); }
        finally { if(cursor!=null) cursor.close(); }
    }

    private void pickBios() {
        Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE); i.setType("*/*");
        startActivityForResult(i,PICK_BIOS);
    }

    private void pickGame() {
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        i.addCategory(Intent.CATEGORY_OPENABLE); i.setType("*/*");
        startActivityForResult(i,PICK_GAME);
    }

    @Override protected void onActivityResult(int requestCode,int resultCode,Intent data) {
        super.onActivityResult(requestCode,resultCode,data);
        if(resultCode!=RESULT_OK || data==null) return;
        Uri uri=data.getData();
        if(uri==null) return;
        if(requestCode==PICK_GAME_FOLDER) { importCueFolder(uri); return; }
        if(requestCode==PICK_BIOS) {
            try {
                android.database.Cursor c=getContentResolver().query(uri,new String[]{android.provider.OpenableColumns.DISPLAY_NAME},null,null,null);
                String name="scph1001.bin";
                if(c!=null) { try { if(c.moveToFirst()) name=c.getString(0); } finally { c.close(); } }
                name=name.replaceAll("[^A-Za-z0-9._-]","_").toLowerCase(java.util.Locale.ROOT);
                if(name.endsWith(".rom")) name=name.substring(0,name.length()-4)+".bin";
                String lower=name;
                if(!(lower.endsWith(".bin")||lower.endsWith(".rom"))) { status.setText("Elegí un archivo BIOS .bin/.rom."); return; }
                File dir=new File(getFilesDir(),"system"); dir.mkdirs();
                try(InputStream in=getContentResolver().openInputStream(uri); FileOutputStream out=new FileOutputStream(new File(dir,name))) {
                    byte[] b=new byte[16384]; int n; while((n=in.read(b))>0) out.write(b,0,n);
                }
                status.setText("BIOS importada: "+name);
            } catch(Exception e) { status.setText("No se pudo importar la BIOS: "+e.getMessage()); }
            return;
        }
        if(requestCode!=PICK_GAME) return;
        try {
            getContentResolver().takePersistableUriPermission(uri,Intent.FLAG_GRANT_READ_URI_PERMISSION);
            File dir=new File(getFilesDir(),"game"); dir.mkdirs();
            String name="disc.bin";
            android.database.Cursor cursor=getContentResolver().query(uri,new String[]{android.provider.OpenableColumns.DISPLAY_NAME},null,null,null);
            if(cursor!=null) { try { if(cursor.moveToFirst()) name=cursor.getString(0); } finally { cursor.close(); } }
            if(name==null || name.trim().isEmpty()) name="disc.bin";
            name=name.replaceAll("[^A-Za-z0-9._-]","_");
            String lower=name.toLowerCase(java.util.Locale.ROOT);
            if(!(lower.endsWith(".bin")||lower.endsWith(".img")||lower.endsWith(".iso")||lower.endsWith(".chd")||lower.endsWith(".pbp"))) {
                status.setText("Formato no admitido. Elegí BIN, IMG, ISO, CHD o PBP.");
                return;
            }
            try(InputStream in=getContentResolver().openInputStream(uri); FileOutputStream out=new FileOutputStream(new File(dir,name))) {
                byte[] b=new byte[32768]; int n; while((n=in.read(b))>0) out.write(b,0,n);
            }
            getPreferences(MODE_PRIVATE).edit().putString("game_file",name).apply();
            startGame(new File(dir,name));
        } catch(Exception e) { status.setText("No se pudo copiar la imagen: "+e.getMessage()); }
    }

    private void startGame(File game) {
        currentGame=game;
        File core=new File(getApplicationInfo().nativeLibraryDir,"libpcsx_rearmed_libretro.so");
        File sys=new File(getFilesDir(),"system"); sys.mkdirs();
        File saves=new File(getFilesDir(),"saves"); saves.mkdirs();
        surface.queueEvent(()->{
            NativeCore.unload();
            boolean ok=NativeCore.load(core.getAbsolutePath(),game.getAbsolutePath(),sys.getAbsolutePath(),saves.getAbsolutePath());
            loaded=ok;
            runOnUiThread(()->status.setText(ok?"Core listo · "+game.getName():NativeCore.lastError()));
        });
    }

    private File stateFile() {
        String name=currentGame==null?"default":currentGame.getName();
        int dot=name.lastIndexOf('.');
        if(dot>0) name=name.substring(0,dot);
        name=name.replaceAll("[^A-Za-z0-9._-]","_");
        return new File(getFilesDir(),name+".state");
    }

    private void saveState() {
        if(!loaded) return;
        surface.queueEvent(()->{
            byte[] bytes=NativeCore.serialize();
            if(bytes!=null) try(FileOutputStream out=new FileOutputStream(stateFile())) { out.write(bytes); }
            catch(Exception ignored) {}
        });
    }

    private void loadState() {
        if(!loaded) return;
        surface.queueEvent(()->{
            try {
                File f=new File(getFilesDir(),"crash1.state");
                if(f.isFile()) {
                    byte[] b=new byte[(int)f.length()];
                    try(java.io.FileInputStream in=new java.io.FileInputStream(f)) { int p=0,n; while(p<b.length&&(n=in.read(b,p,b.length-p))>0)p+=n; }
                    NativeCore.unserialize(b);
                }
            } catch(Exception ignored) {}
        });
    }

    private void rescanPads() {
        pads.clear();
        for(int id:InputDevice.getDeviceIds()) {
            InputDevice d=InputDevice.getDevice(id);
            if(isPhysicalPad(d)) pads.add(id);
        }
        for(int i=0;i<16;i++) NativeCore.setButton(i,false);
        applyTouchPolicy();
    }

    private boolean isPhysicalPad(InputDevice d) {
        if(d==null || d.isVirtual()) return false;
        int s=d.getSources();
        boolean pad=(s & InputDevice.SOURCE_GAMEPAD)==InputDevice.SOURCE_GAMEPAD ||
                    (s & InputDevice.SOURCE_JOYSTICK)==InputDevice.SOURCE_JOYSTICK;
        return pad;
    }

    private void applyTouchPolicy() {
        boolean visible=hasTouch && pads.isEmpty();
        if(touch!=null) {
            touch.setControlsEnabled(visible);
            touch.setEnabled(visible);
            touch.setFocusable(visible);
            touch.setVisibility(visible?View.VISIBLE:View.GONE);
        }
    }

    @Override public void onInputDeviceAdded(int id) { rescanPads(); }
    @Override public void onInputDeviceRemoved(int id) { rescanPads(); }
    @Override public void onInputDeviceChanged(int id) { rescanPads(); }

    @Override protected void onPause() {
        if(surface!=null) surface.onPause();
        if(loaded) NativeCore.saveRam();
        if(audio!=null) audio.pause();
        super.onPause();
    }

    @Override protected void onResume() {
        super.onResume();
        if(surface!=null) surface.onResume();
        if(audio!=null) audio.play();
        if(inputManager!=null) rescanPads();
    }

    @Override public boolean onKeyDown(int keyCode,KeyEvent e) {
        if(keyCode==KeyEvent.KEYCODE_MENU || keyCode==KeyEvent.KEYCODE_BACK) { showMenu(); return true; }
        if(!loaded) return super.onKeyDown(keyCode,e);
        int id=mapKey(keyCode);
        if(id>=0) { NativeCore.setButton(id,true); return true; }
        if(keyCode==KeyEvent.KEYCODE_MENU) { showMenu(); return true; }
        return super.onKeyDown(keyCode,e);
    }
    @Override public boolean onKeyUp(int keyCode,KeyEvent e) {
        if(!loaded) return super.onKeyUp(keyCode,e);
        int id=mapKey(keyCode);
        if(id>=0) { NativeCore.setButton(id,false); return true; }
        return super.onKeyUp(keyCode,e);
    }
    private int mapKey(int k) {
        switch(k) {
            case KeyEvent.KEYCODE_DPAD_CENTER: case KeyEvent.KEYCODE_ENTER:return CROSS;
            case KeyEvent.KEYCODE_DPAD_UP:return 4; case KeyEvent.KEYCODE_DPAD_DOWN:return 5;
            case KeyEvent.KEYCODE_DPAD_LEFT:return 6; case KeyEvent.KEYCODE_DPAD_RIGHT:return 7;
            case KeyEvent.KEYCODE_BUTTON_A:return CROSS; case KeyEvent.KEYCODE_BUTTON_B:return CIRCLE;
            case KeyEvent.KEYCODE_BUTTON_Y:return TRIANGLE; case KeyEvent.KEYCODE_BUTTON_X:return SQUARE;
            case KeyEvent.KEYCODE_BUTTON_L1:return 10; case KeyEvent.KEYCODE_BUTTON_R1:return 11;
            case KeyEvent.KEYCODE_BUTTON_L2:return 12; case KeyEvent.KEYCODE_BUTTON_R2:return 13;
            case KeyEvent.KEYCODE_BUTTON_SELECT:return 2; case KeyEvent.KEYCODE_BUTTON_START:return 3;
            case KeyEvent.KEYCODE_BUTTON_THUMBL:return 14; case KeyEvent.KEYCODE_BUTTON_THUMBR:return 15;
            default:return -1;
        }
    }

    @Override public boolean onGenericMotionEvent(MotionEvent e) {
        if((e.getSource() & InputDevice.SOURCE_JOYSTICK)==InputDevice.SOURCE_JOYSTICK &&
           e.getAction()==MotionEvent.ACTION_MOVE) {
            float x=e.getAxisValue(MotionEvent.AXIS_X), y=e.getAxisValue(MotionEvent.AXIS_Y);
            if(Math.abs(x)<.15f) x=e.getAxisValue(MotionEvent.AXIS_HAT_X);
            if(Math.abs(y)<.15f) y=e.getAxisValue(MotionEvent.AXIS_HAT_Y);
            NativeCore.setButton(6,x<-.45f); NativeCore.setButton(7,x>.45f);
            NativeCore.setButton(4,y<-.45f); NativeCore.setButton(5,y>.45f);
            NativeCore.setButton(12,e.getAxisValue(MotionEvent.AXIS_LTRIGGER)>.5f);
            NativeCore.setButton(13,e.getAxisValue(MotionEvent.AXIS_RTRIGGER)>.5f);
            return true;
        }
        return super.onGenericMotionEvent(e);
    }

    public void writeAudio(short[] pcm) {
        if(audio!=null && audio.getPlayState()==AudioTrack.PLAYSTATE_PLAYING)
            audio.write(pcm,0,pcm.length);
    }

    @Override protected void onDestroy() {
        if(inputManager!=null) inputManager.unregisterInputDeviceListener(this);
        if(audio!=null) { audio.pause(); audio.flush(); audio.release(); audio=null; }
        if(loaded) NativeCore.unload();
        NativeCore.setActivity(null);
        super.onDestroy();
    }
}
