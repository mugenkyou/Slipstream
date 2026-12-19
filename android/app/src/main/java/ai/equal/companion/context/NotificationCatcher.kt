package ai.equal.companion.context

import ai.equal.companion.EqualApp
import ai.equal.companion.data.jsonOf
import android.app.Notification
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** Captures notifications (deliveries, bank alerts, chats) as context, batched. Opt-in via system settings. */
class NotificationCatcher : NotificationListenerService() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val buffer = ArrayList<Map<String, Any>>()
    private var flushScheduled = false

    override fun onNotificationPosted(sbn: StatusBarNotification) {
        if (sbn.packageName == packageName || sbn.isOngoing) return
        val n = sbn.notification
        if (n.flags and Notification.FLAG_GROUP_SUMMARY != 0) return
        val title = n.extras.getCharSequence(Notification.EXTRA_TITLE)?.toString().orEmpty()
        val text = (n.extras.getCharSequence(Notification.EXTRA_BIG_TEXT) ?: n.extras.getCharSequence(Notification.EXTRA_TEXT))
            ?.toString().orEmpty()
        if (title.isBlank() && text.isBlank()) return
        val app = runCatching {
            packageManager.getApplicationLabel(packageManager.getApplicationInfo(sbn.packageName, 0)).toString()
        }.getOrDefault(sbn.packageName)
        synchronized(buffer) {
            buffer += mapOf("package" to sbn.packageName, "app" to app, "title" to title.take(200),
                "text" to text.take(500), "time" to sbn.postTime)
            if (!flushScheduled) {
                flushScheduled = true
                scope.launch { delay(30_000); flush() }
            }
        }
    }

    private suspend fun flush() {
        val batch = synchronized(buffer) { flushScheduled = false; buffer.toList().also { buffer.clear() } }
        if (batch.isEmpty()) return
        runCatching { EqualApp.instance.api.post("/api/v1/context/ingest", jsonOf("notifications" to batch)) }
    }
}
