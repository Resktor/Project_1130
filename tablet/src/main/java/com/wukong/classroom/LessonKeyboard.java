package com.wukong.classroom;

import android.content.Context;
import android.view.inputmethod.InputMethodManager;
import android.webkit.WebView;

/** Handle a late IME show after WebView has already blurred the speaking answer. */
public final class LessonKeyboard {
    private LessonKeyboard() {}

    public static void attach(WebView view, String localRoot) {
        // adjustResize can arrive after the input has been replaced by feedback.
        // Check the current document, not a saved editor or the previous task.
        view.addOnLayoutChangeListener((v, l, t, r, b, oldL, oldT, oldR, oldB) -> {
            if (r - l != oldR - oldL || b - t >= oldB - oldT) return;
            view.postOnAnimation(() -> {
                String url = view.getUrl();
                if (!view.hasWindowFocus() || url == null || !url.startsWith(localRoot)) return;
                view.evaluateJavascript(
                    "!!document.querySelector('[data-dismiss-keyboard]') && " +
                    "!document.activeElement?.matches('input,textarea,select,[contenteditable]')",
                    dismiss -> {
                        if (!"true".equals(dismiss) || !view.hasWindowFocus()
                                || !url.equals(view.getUrl()) || view.getHeight() != b - t) return;
                        InputMethodManager ime = (InputMethodManager)
                                view.getContext().getSystemService(Context.INPUT_METHOD_SERVICE);
                        if (ime != null) ime.hideSoftInputFromWindow(view.getWindowToken(), 0);
                    });
            });
        });
    }
}
