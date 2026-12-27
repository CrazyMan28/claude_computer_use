package dev.ccu.phone.web

import android.annotation.SuppressLint
import android.content.Context
import android.content.res.AssetManager
import android.view.ViewGroup.LayoutParams
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.WindowInsets
import android.webkit.PermissionRequest
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.core.net.toUri
import androidx.core.view.WindowInsetsCompat
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.ServiceWorkerControllerCompat
import androidx.webkit.WebViewAssetLoader
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import dev.ccu.phone.BuildConfig
import dev.ccu.phone.core.Json
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.IOException

/**
 * The shared web UI from the app's own assets. Every other address, for a page or for
 * anything on it, is refused, so nothing here can reach the network by itself.
 */
@SuppressLint("ViewConstructor", "RequiresFeature") // supported() is checked before this is made
class WebUi(context: Context, private val scope: CoroutineScope, private val bridge: UiBridge, start: Float, private val crashed: () -> Unit) : WebView(context) {
    private var page: JavaScriptReplyProxy? = null

    /** Called when the page moved, so the back gesture knows whether there is somewhere to go. */
    var onHistory: () -> Unit = {}

    init {
        // Or a web view tells its page that the screen is 0 high, and the bottom bar ends up right under the text.
        layoutParams = LayoutParams(MATCH_PARENT, MATCH_PARENT)
        setWebContentsDebuggingEnabled(BuildConfig.DEBUG)
        @SuppressLint("SetJavaScriptEnabled") // our own page, and the bridge can't sign
        settings.javaScriptEnabled = true
        settings.allowFileAccess = false
        settings.allowContentAccess = false
        settings.mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
        settings.setGeolocationEnabled(false)
        settings.javaScriptCanOpenWindowsAutomatically = false
        settings.setSupportMultipleWindows(false)
        settings.cacheMode = WebSettings.LOAD_NO_CACHE
        setBackgroundColor(context.getColor(dev.ccu.phone.R.color.wall))
        blockServiceWorkers()
        webViewClient = Client(WebViewAssetLoader.Builder().addPathHandler("/", UiFiles(context.assets)).build())
        webChromeClient = object : WebChromeClient() {
            override fun onPermissionRequest(request: PermissionRequest) = request.deny()
        }
        connect(start)
        loadUrl(PAGE)
    }

    /** How much of the page the system's own bar at the bottom lies over, in the page's measure. The page keeps its buttons above that. */
    var room = start
        set(value) {
            if (field == value) return
            field = value
            sayRoom()
        }
    private var said: Pair<JavaScriptReplyProxy, Float>? = null

    private fun sayRoom() {
        val now = (page ?: return) to room
        if (now == said) return
        said = now
        send(mapOf("type" to "room", "bottom" to room.toDouble()))
    }

    /** The app makes room for the keyboard and says [room] itself. Some versions of WebView would do both once more. */
    override fun onApplyWindowInsets(insets: WindowInsets): WindowInsets = super.onApplyWindowInsets(WindowInsetsCompat.CONSUMED.toWindowInsets()!!)

    /** Tells the page that something happened. */
    fun send(event: Map<String, Any?>) {
        page?.postMessage(Json.write(mapOf("event" to event)))
    }

    private fun connect(start: Float) {
        WebViewCompat.addWebMessageListener(this, "ccuNative", setOf(ORIGIN)) { _, message, origin, mainFrame, reply ->
            if (mainFrame && origin == ORIGIN.toUri()) {
                page = reply
                sayRoom()
                message.data?.let { text ->
                    scope.launch {
                        withContext(Dispatchers.Default) { bridge.handle(text) }?.let(reply::postMessage)
                    }
                }
            }
        }
        WebViewCompat.addDocumentStartJavaScript(this, HOST_SCRIPT.replace("'ROOM'", start.toString()), setOf(ORIGIN))
    }

    private fun blockServiceWorkers() {
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.SERVICE_WORKER_BASIC_USAGE)) return
        val s = ServiceWorkerControllerCompat.getInstance().serviceWorkerWebSettings
        if (WebViewFeature.isFeatureSupported(WebViewFeature.SERVICE_WORKER_BLOCK_NETWORK_LOADS)) s.blockNetworkLoads = true
        if (WebViewFeature.isFeatureSupported(WebViewFeature.SERVICE_WORKER_FILE_ACCESS)) s.allowFileAccess = false
        if (WebViewFeature.isFeatureSupported(WebViewFeature.SERVICE_WORKER_CONTENT_ACCESS)) s.allowContentAccess = false
    }

    private inner class Client(private val files: WebViewAssetLoader) : WebViewClient() {
        override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse =
            (if (request.method == "GET") files.shouldInterceptRequest(request.url) else null) ?: refused()

        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean =
            request.url.buildUpon().fragment(null).build() != PAGE.toUri()

        override fun doUpdateVisitedHistory(view: WebView, url: String?, isReload: Boolean) = onHistory()

        override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
            crashed()
            return true
        }
    }

    companion object {
        const val ORIGIN = "https://appassets.androidplatform.net"
        const val PAGE = "$ORIGIN/index.html"

        /** Without these two there is no safe bridge, so the app asks for a WebView update instead. */
        fun supported(): Boolean = WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER) &&
            WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT)

        private fun refused() = WebResourceResponse("text/plain", "utf-8", 403, "Blocked", emptyMap(), null)
    }
}

/** Serves `assets/ui`, and says no to whatever isn't there instead of asking the network. */
class UiFiles(private val assets: AssetManager) : WebViewAssetLoader.PathHandler {
    override fun handle(path: String): WebResourceResponse {
        val type = TYPES[path.substringAfterLast('.', "")]
        val body = if (type == null || ".." in path) null else try {
            assets.open("ui/$path")
        } catch (_: IOException) {
            null
        }
        if (body == null) return WebResourceResponse("text/plain", "utf-8", 404, "Not found", emptyMap(), null)
        return WebResourceResponse(type, if (type!!.startsWith("font") || type.startsWith("image/png")) null else "utf-8", 200, "OK", HEADERS, body)
    }

    companion object {
        val TYPES = mapOf("html" to "text/html", "js" to "text/javascript", "mjs" to "text/javascript", "css" to "text/css",
            "json" to "application/json", "svg" to "image/svg+xml", "png" to "image/png", "woff2" to "font/woff2")

        /** On top of the page's own policy, so a mistake there still can't reach the network. */
        val HEADERS = mapOf(
            "Content-Security-Policy" to "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; " +
                "connect-src 'none'; frame-src 'none'; worker-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'",
            "X-Content-Type-Options" to "nosniff",
            "Cache-Control" to "no-store")
    }
}

/** Runs before the page's own scripts and gives it `window.ccu`. */
private const val HOST_SCRIPT = """
(() => {
  'use strict';
  const native = window.ccuNative;
  if (!native || window.top !== window) return;
  const waiting = new Map(), listeners = new Set();
  let last = 0;
  const send = (m) => native.postMessage(JSON.stringify(m));
  native.onmessage = (e) => {
    const m = JSON.parse(e.data);
    if (m.event) {
      for (const fn of [...listeners]) try { fn(m.event); } catch (x) { console.error(x); }
      return;
    }
    const done = waiting.get(m.id);
    waiting.delete(m.id);
    if (done) done({ status: m.status, body: m.body });
  };
  Object.defineProperty(window, 'ccu', { value: Object.freeze({
    platform: 'phone',
    room: 'ROOM', // as [room], for the first picture of the page. Later changes come as an event
    call: (method, path, body) => new Promise((resolve) => {
      const id = ++last;
      waiting.set(id, resolve);
      send({ do: 'call', id, method: String(method), path: String(path), body: body === undefined ? null : body });
    }),
    onEvent: (fn) => { listeners.add(fn); return () => listeners.delete(fn); },
    openApproval: (id) => send({ do: 'openApproval', id: String(id) }),
    openSignIn: () => send({ do: 'openSignIn' }),
    pair: () => send({ do: 'pair' }),
    copy: (text) => send({ do: 'copy', text: String(text) }),
    dim: (on) => send({ do: 'dim', on: Boolean(on) }),
  }) });
})();
"""
