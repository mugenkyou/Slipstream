package ai.equal.companion.device

import ai.equal.companion.EqualApp
import ai.equal.companion.data.JSON
import ai.equal.companion.data.jsonOf
import ai.equal.companion.data.obj
import ai.equal.companion.data.str
import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.app.SearchManager
import android.content.Intent
import android.graphics.Path
import android.graphics.Rect
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import java.net.URLEncoder

/**
 * "Phone hands": lets the user's own Slipstream agent read the screen and operate apps — only after the user turns it
 * on in Android Settings → Accessibility. Keeps its own connection to the backend, so it works with the app closed.
 */
class PhoneHands : AccessibilityService() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private var streamJob: Job? = null
    private var helloJob: Job? = null
    private val nodes = HashMap<Int, AccessibilityNodeInfo>()

    override fun onServiceConnected() {
        super.onServiceConnected()
        instance = this
        helloJob = scope.launch {
            while (isActive) { hello(); delay(30_000) }
        }
        streamJob = scope.launch {
            while (isActive) {
                try {
                    val api = EqualApp.instance.api
                    val tasks = runCatching { api.get("/api/v1/tasks?limit=30") as JsonArray }.getOrNull()
                    if (tasks != null) TaskNotifications.reconcile(this@PhoneHands, tasks.filterIsInstance<JsonObject>())
                    api.events().collect { ev ->
                        if (ev.str("type") == "phone.command") handle(ev.obj("data") ?: return@collect)
                        TaskNotifications.onEvent(this@PhoneHands, ev)
                    }
                } catch (_: Exception) { }
                delay(3000)
            }
        }
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {}
    override fun onInterrupt() {}

    override fun onDestroy() {
        instance = null
        scope.cancel()
        super.onDestroy()
    }

    private suspend fun hello() {
        val pm = getSystemService(PowerManager::class.java)
        runCatching {
            EqualApp.instance.api.post("/api/v1/phone/hello", jsonOf("model" to "${Build.MANUFACTURER} ${Build.MODEL}",
                "android" to Build.VERSION.RELEASE, "hands" to true, "screen_on" to pm.isInteractive))
        }
    }

    private fun handle(cmd: JsonObject) {
        val id = cmd.str("cmd_id") ?: return
        val op = cmd.str("op") ?: return
        val args = cmd.obj("args")
        scope.launch {
            val reply = try {
                val data = execute(op, args)
                jsonOf("cmd_id" to id, "ok" to true, "data" to data)
            } catch (e: Exception) {
                jsonOf("cmd_id" to id, "ok" to false, "error" to (e.message ?: e.toString()))
            }
            withContext(Dispatchers.IO) { runCatching { EqualApp.instance.api.post("/api/v1/phone/result", reply) } }
        }
    }

    private suspend fun execute(op: String, a: JsonObject?): Map<String, Any?> = when (op) {
        "snapshot" -> snapshot()
        "tap" -> { tap(index(a)); settle(); mapOf("tapped" to true) }
        "type" -> { type(index(a), a.str("text").orEmpty()); settle(); mapOf("typed" to true) }
        "scroll_down" -> { scroll(true); settle(); mapOf() }
        "scroll_up" -> { scroll(false); settle(); mapOf() }
        "back" -> { performGlobalAction(GLOBAL_ACTION_BACK); settle(); mapOf() }
        "home" -> { performGlobalAction(GLOBAL_ACTION_HOME); settle(); mapOf() }
        "wait" -> { delay(1500); mapOf() }
        "open_app" -> { openApp(a.str("package"), a.str("app")); settle(1600); mapOf("opened" to true) }
        "search_in_app" -> { searchInApp(a.str("package"), a.str("app"), a.str("query").orEmpty()); settle(2200); mapOf() }
        "open_url" -> { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(a.str("url"))).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); settle(1600); mapOf() }
        else -> throw IllegalArgumentException("unknown op $op")
    }

    private fun index(a: JsonObject?): Int = a.str("index")?.toDoubleOrNull()?.toInt() ?: throw IllegalArgumentException("index missing")

    private suspend fun settle(ms: Long = 900) = delay(ms)

    // ---- observe -------------------------------------------------------------------------------
    private fun snapshot(): Map<String, Any?> {
        nodes.clear()
        val root = rootInActiveWindow ?: throw IllegalStateException("No readable screen (locked, or a secure app).")
        val out = ArrayList<Map<String, Any?>>()
        fun walk(n: AccessibilityNodeInfo?, depth: Int) {
            if (n == null || out.size >= 120 || depth > 40) return
            if (n.isVisibleToUser) {
                val text = n.text?.toString()?.trim().orEmpty()
                val desc = n.contentDescription?.toString()?.trim().orEmpty()
                val id = n.viewIdResourceName?.substringAfter(":id/").orEmpty()
                val useful = text.isNotEmpty() || desc.isNotEmpty() || n.isClickable || n.isEditable || n.isScrollable
                if (useful) {
                    val i = out.size
                    nodes[i] = n
                    val r = Rect().also { n.getBoundsInScreen(it) }
                    out += mapOf("i" to i, "cls" to (n.className?.toString()?.substringAfterLast('.') ?: ""),
                        "text" to text.take(120), "desc" to desc.take(120), "id" to id.take(40),
                        "clickable" to n.isClickable, "editable" to n.isEditable, "scrollable" to n.isScrollable,
                        "bounds" to listOf(r.left, r.top, r.right, r.bottom))
                }
            }
            for (c in 0 until n.childCount) walk(n.getChild(c), depth + 1)
        }
        walk(root, 0)
        return mapOf("package" to (root.packageName?.toString() ?: ""), "nodes" to out)
    }

    // ---- act ---------------------------------------------------------------------------------------
    private fun tap(i: Int) {
        val n = nodes[i] ?: throw IllegalArgumentException("element $i is not on screen any more")
        var t: AccessibilityNodeInfo? = n
        while (t != null && !t.isClickable) t = t.parent
        if (t?.performAction(AccessibilityNodeInfo.ACTION_CLICK) == true) return
        val r = Rect().also { n.getBoundsInScreen(it) }
        gestureTap(r.exactCenterX(), r.exactCenterY())
    }

    private fun gestureTap(x: Float, y: Float) {
        val p = Path().apply { moveTo(x, y) }
        dispatchGesture(GestureDescription.Builder().addStroke(GestureDescription.StrokeDescription(p, 0, 60)).build(), null, null)
    }

    private fun type(i: Int, text: String) {
        val n = nodes[i] ?: throw IllegalArgumentException("element $i is not on screen any more")
        n.performAction(AccessibilityNodeInfo.ACTION_FOCUS)
        val b = Bundle().apply { putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text) }
        if (!n.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, b)) throw IllegalStateException("field is not editable")
        if (Build.VERSION.SDK_INT >= 30) {
            n.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.id)
        }
    }

    private fun scroll(forward: Boolean) {
        val target = nodes.values.firstOrNull { it.isScrollable }
        val action = if (forward) AccessibilityNodeInfo.ACTION_SCROLL_FORWARD else AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD
        if (target?.performAction(action) == true) return
        val dm = resources.displayMetrics
        val x = dm.widthPixels / 2f
        val (y1, y2) = if (forward) dm.heightPixels * 0.75f to dm.heightPixels * 0.3f else dm.heightPixels * 0.3f to dm.heightPixels * 0.75f
        val p = Path().apply { moveTo(x, y1); lineTo(x, y2) }
        dispatchGesture(GestureDescription.Builder().addStroke(GestureDescription.StrokeDescription(p, 0, 300)).build(), null, null)
    }

    private fun resolvePackage(pkg: String?, app: String?): String? {
        val pm = packageManager
        if (!pkg.isNullOrBlank() && pm.getLaunchIntentForPackage(pkg) != null) return pkg
        val name = (app ?: pkg ?: return null).lowercase()
        val launcher = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        return pm.queryIntentActivities(launcher, 0).firstOrNull {
            it.loadLabel(pm).toString().lowercase().contains(name)
        }?.activityInfo?.packageName
    }

    private fun openApp(pkg: String?, app: String?) {
        val p = resolvePackage(pkg, app) ?: throw IllegalArgumentException("${app ?: pkg} isn't installed")
        startActivity(packageManager.getLaunchIntentForPackage(p)!!.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    private fun searchInApp(pkg: String?, app: String?, q: String) {
        val enc = URLEncoder.encode(q, "UTF-8")
        val p = resolvePackage(pkg, app)
        val intent = when (p) {
            "com.google.android.youtube" -> Intent(Intent.ACTION_SEARCH).setPackage(p).putExtra(SearchManager.QUERY, q)
            "com.android.vending" -> Intent(Intent.ACTION_VIEW, Uri.parse("market://search?q=$enc"))
            "com.google.android.apps.maps" -> Intent(Intent.ACTION_VIEW, Uri.parse("geo:0,0?q=$enc")).setPackage(p)
            "com.spotify.music" -> Intent(Intent.ACTION_VIEW, Uri.parse("spotify:search:$enc"))
            null -> Intent(Intent.ACTION_VIEW, Uri.parse("https://www.google.com/search?q=$enc"))
            else -> Intent(Intent.ACTION_SEARCH).setPackage(p).putExtra(SearchManager.QUERY, q)
        }.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        try {
            startActivity(intent)
        } catch (e: Exception) {
            openApp(p, app) // app has no search entry point: open it and let the agent search on screen
        }
    }

    companion object {
        @Volatile var instance: PhoneHands? = null
        val isOn get() = instance != null
    }
}

/** Parses JSON lazily (kept for symmetry with other device helpers). */
internal fun parseJson(s: String) = JSON.parseToJsonElement(s)
