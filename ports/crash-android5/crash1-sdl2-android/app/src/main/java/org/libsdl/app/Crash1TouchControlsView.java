package org.libsdl.app;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.util.SparseIntArray;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;

import java.util.ArrayList;
import java.util.List;

/**
 * Lightweight Android 5.1-compatible virtual pad for the SDL2 Crash 1 runtime.
 *
 * The controls deliberately use the exact Android key codes that SDLActivity
 * translates into the runtime's existing keyboard bindings:
 * arrows -> D-pad, Z -> Cross/jump, A -> Square/spin, X/S -> Circle/Triangle,
 * Enter -> Start. No parallel PS1 input implementation is introduced here.
 */
final class Crash1TouchControlsView extends View {
    private static final int NO_KEY = 0;

    private static final class Control {
        final float x;
        final float y;
        final int keyCode;
        final String label;

        Control(float x, float y, int keyCode, String label) {
            this.x = x;
            this.y = y;
            this.keyCode = keyCode;
            this.label = label;
        }
    }

    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint outline = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint text = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final SparseIntArray pointerKeys = new SparseIntArray();
    private final SparseIntArray keyHolders = new SparseIntArray();
    private final List<Control> controls = new ArrayList<>();
    private float radius;

    Crash1TouchControlsView(Context context) {
        super(context);
        setLayerType(View.LAYER_TYPE_HARDWARE, null);
        setClickable(true);
        fill.setStyle(Paint.Style.FILL);
        outline.setStyle(Paint.Style.STROKE);
        outline.setStrokeWidth(dp(1.5f));
        outline.setColor(0xBFFFFFFF);
        text.setColor(0xFFFFFFFF);
        text.setTextAlign(Paint.Align.CENTER);
        text.setFakeBoldText(true);
        setContentDescription("Crash virtual controls: directional pad, jump, spin and Start");
    }

    private float dp(float value) {
        return value * getResources().getDisplayMetrics().density;
    }

    @Override
    protected void onSizeChanged(int width, int height, int oldWidth, int oldHeight) {
        super.onSizeChanged(width, height, oldWidth, oldHeight);
        controls.clear();
        radius = Math.max(dp(24), Math.min(width, height) * 0.066f);
        float dpadX = width * 0.145f;
        float dpadY = height * 0.735f;
        float step = radius * 1.34f;

        controls.add(new Control(dpadX, dpadY - step, KeyEvent.KEYCODE_DPAD_UP, "▲"));
        controls.add(new Control(dpadX, dpadY + step, KeyEvent.KEYCODE_DPAD_DOWN, "▼"));
        controls.add(new Control(dpadX - step, dpadY, KeyEvent.KEYCODE_DPAD_LEFT, "◀"));
        controls.add(new Control(dpadX + step, dpadY, KeyEvent.KEYCODE_DPAD_RIGHT, "▶"));

        float actionX = width * 0.835f;
        float actionY = height * 0.735f;
        float actionStep = radius * 1.42f;
        controls.add(new Control(actionX, actionY - actionStep,
                KeyEvent.KEYCODE_S, "△"));
        controls.add(new Control(actionX - actionStep, actionY,
                KeyEvent.KEYCODE_A, "□"));
        controls.add(new Control(actionX + actionStep, actionY,
                KeyEvent.KEYCODE_X, "○"));
        controls.add(new Control(actionX, actionY + actionStep,
                KeyEvent.KEYCODE_Z, "✕"));

        controls.add(new Control(width * 0.50f, height * 0.91f,
                KeyEvent.KEYCODE_ENTER, "START"));
        text.setTextSize(radius * 0.66f);
        invalidate();
    }

    private Control hit(float x, float y) {
        Control best = null;
        float bestDistance = Float.MAX_VALUE;
        float hitRadius = radius * 1.18f;
        for (Control control : controls) {
            float dx = x - control.x;
            float dy = y - control.y;
            float distance = dx * dx + dy * dy;
            if (distance <= hitRadius * hitRadius && distance < bestDistance) {
                best = control;
                bestDistance = distance;
            }
        }
        return best;
    }

    private void pressKey(int keyCode) {
        if (keyCode == NO_KEY) return;
        int holders = keyHolders.get(keyCode, 0);
        keyHolders.put(keyCode, holders + 1);
        if (holders == 0) SDLActivity.onNativeKeyDown(keyCode);
    }

    private void releaseKey(int keyCode) {
        if (keyCode == NO_KEY) return;
        int holders = keyHolders.get(keyCode, 0);
        if (holders <= 1) {
            keyHolders.delete(keyCode);
            if (holders == 1) SDLActivity.onNativeKeyUp(keyCode);
        } else {
            keyHolders.put(keyCode, holders - 1);
        }
    }

    private void updatePointer(int pointerId, float x, float y) {
        Control control = hit(x, y);
        int nextKey = control == null ? NO_KEY : control.keyCode;
        int oldKey = pointerKeys.get(pointerId, NO_KEY);
        if (oldKey == nextKey) return;
        if (oldKey != NO_KEY) releaseKey(oldKey);
        if (nextKey != NO_KEY) pressKey(nextKey);
        if (nextKey == NO_KEY) pointerKeys.delete(pointerId);
        else pointerKeys.put(pointerId, nextKey);
        invalidate();
    }

    private void releasePointer(int pointerId) {
        int keyCode = pointerKeys.get(pointerId, NO_KEY);
        if (keyCode != NO_KEY) releaseKey(keyCode);
        pointerKeys.delete(pointerId);
        invalidate();
    }

    private void releaseAllPointers() {
        for (int i = pointerKeys.size() - 1; i >= 0; --i) {
            releaseKey(pointerKeys.valueAt(i));
        }
        pointerKeys.clear();
        invalidate();
    }

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        final int action = event.getActionMasked();
        switch (action) {
            case MotionEvent.ACTION_DOWN:
            case MotionEvent.ACTION_POINTER_DOWN: {
                int index = event.getActionIndex();
                updatePointer(event.getPointerId(index),
                        event.getX(index), event.getY(index));
                return true;
            }
            case MotionEvent.ACTION_MOVE:
                for (int i = 0; i < event.getPointerCount(); ++i) {
                    updatePointer(event.getPointerId(i), event.getX(i), event.getY(i));
                }
                return true;
            case MotionEvent.ACTION_POINTER_UP:
            case MotionEvent.ACTION_UP: {
                int index = event.getActionIndex();
                releasePointer(event.getPointerId(index));
                return true;
            }
            case MotionEvent.ACTION_CANCEL:
                releaseAllPointers();
                return true;
            default:
                return true;
        }
    }

    @Override
    protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        for (Control control : controls) {
            boolean pressed = keyHolders.get(control.keyCode, 0) > 0;
            fill.setColor(pressed ? 0xA83383C6 : 0x64202020);
            canvas.drawCircle(control.x, control.y, radius, fill);
            canvas.drawCircle(control.x, control.y, radius, outline);
            float baseline = control.y - (text.ascent() + text.descent()) * 0.5f;
            if ("START".equals(control.label)) {
                text.setTextSize(radius * 0.48f);
            } else {
                text.setTextSize(radius * 0.72f);
            }
            canvas.drawText(control.label, control.x, baseline, text);
        }
    }

    @Override
    protected void onDetachedFromWindow() {
        releaseAllPointers();
        super.onDetachedFromWindow();
    }
}
