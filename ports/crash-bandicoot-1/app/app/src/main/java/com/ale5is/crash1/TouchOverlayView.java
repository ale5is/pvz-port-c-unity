package com.ale5is.crash1;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Color;
import android.view.MotionEvent;
import android.view.View;
import java.util.HashMap;
import java.util.Map;

final class TouchOverlayView extends View {
    private final Paint paint = new Paint(3);
    private final Map<Integer, Integer> pointers = new HashMap<>();
    private boolean enabled = true;

    TouchOverlayView(Context context) {
        super(context);
        setClickable(true);
    }

    void setControlsEnabled(boolean value) {
        enabled = value;
        if (!value) {
            pointers.clear();
            publish();
        }
        invalidate();
    }

    private int maskAt(float x, float y) {
        float w = getWidth(), h = getHeight();
        if (y < h * .48f) return 0;
        int m = 0;
        float dx = x / w, dy = y / h;
        if (dx < .43f) {
            float cx = .20f, cy = .76f;
            float ax = dx - cx, ay = dy - cy;
            if (Math.abs(ax) > Math.abs(ay)) m |= ax < -.035f ? (1 << 6) : ax > .035f ? (1 << 7) : 0;
            else m |= ay < -.035f ? (1 << 4) : ay > .035f ? (1 << 5) : 0;
        } else {
            if (dy > .90f && dx > .45f && dx <= .60f) m |= (1 << 2); // Select
            if (dy > .90f && dx > .60f && dx <= .75f) m |= (1 << 3); // Start
            if (dx > .83f && dy > .70f) m |= (1 << 8);       // Cross
            if (dx > .67f && dx <= .83f && dy > .54f && dy <= .78f) m |= (1 << 0); // Circle
            if (dx > .68f && dx <= .84f && dy > .78f) m |= (1 << 9); // Square
            if (dx > .84f && dy > .52f && dy <= .70f) m |= (1 << 1); // Triangle
            if (dx > .50f && dx <= .68f && dy > .52f && dy <= .72f) m |= (1 << 10); // L1
            if (dx > .50f && dx <= .68f && dy > .72f) m |= (1 << 11); // R1
        }
        return m;
    }

    private void publish() {
        int combined = 0;
        for (int value : pointers.values()) combined |= value;
        for (int id = 0; id < 16; id++) NativeCore.setTouchButton(id, (combined & (1 << id)) != 0);
    }

    @Override public boolean onTouchEvent(MotionEvent event) {
        if (!enabled) return false;
        int action = event.getActionMasked();
        int index = event.getActionIndex();
        if (action == MotionEvent.ACTION_DOWN || action == MotionEvent.ACTION_POINTER_DOWN || action == MotionEvent.ACTION_MOVE) {
            if (action == MotionEvent.ACTION_MOVE) {
                for (int i = 0; i < event.getPointerCount(); i++)
                    pointers.put(event.getPointerId(i), maskAt(event.getX(i), event.getY(i)));
            } else {
                pointers.put(event.getPointerId(index), maskAt(event.getX(index), event.getY(index)));
            }
            publish();
            invalidate();
            return true;
        }
        if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_POINTER_UP || action == MotionEvent.ACTION_CANCEL) {
            if (action == MotionEvent.ACTION_CANCEL) pointers.clear();
            else pointers.remove(event.getPointerId(index));
            publish();
            invalidate();
            return true;
        }
        return true;
    }

    @Override protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        if (!enabled) return;
        float w = getWidth(), h = getHeight();
        paint.setColor(Color.argb(78, 255, 255, 255));
        paint.setStyle(Paint.Style.STROKE); paint.setStrokeWidth(4);
        canvas.drawCircle(w*.20f,h*.76f,Math.min(w,h)*.105f,paint);
        canvas.drawCircle(w*.76f,h*.70f,Math.min(w,h)*.12f,paint);
        paint.setStyle(Paint.Style.FILL); paint.setTextSize(34);
        paint.setColor(Color.argb(150,255,255,255));
        canvas.drawText("▲",w*.82f,h*.63f,paint);
        canvas.drawText("●",w*.72f,h*.75f,paint);
        canvas.drawText("■",w*.72f,h*.86f,paint);
        canvas.drawText("✕",w*.86f,h*.86f,paint);
        canvas.drawText("◀  ▲  ▼  ▶",w*.09f,h*.78f,paint);
        paint.setTextSize(20);
        canvas.drawText("SELECT",w*.46f,h*.95f,paint);
        canvas.drawText("START",w*.62f,h*.95f,paint);
    }
}
