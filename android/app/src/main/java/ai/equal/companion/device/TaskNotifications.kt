package ai.equal.companion.device

import ai.equal.companion.MainActivity
import ai.equal.companion.data.num
import ai.equal.companion.data.obj
import ai.equal.companion.data.str
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import kotlinx.serialization.json.JsonObject

object TaskNotifications {
    const val CHANNEL = "agents"
    const val OPEN_TASK = "ai.equal.companion.OPEN_TASK"
    const val TASK_ID = "task_id"

    private val active = setOf("CREATED", "PLANNING", "RUNNING", "SYNTHESIZING")

    fun onEvent(context: Context, event: JsonObject) {
        if (event.str("type") != "task.status") return
        val id = event.str("task_id") ?: return
        val task = event.obj("data") ?: return
        update(context, id, task)
    }

    fun reconcile(context: Context, tasks: List<JsonObject>) {
        val now = System.currentTimeMillis() / 1000.0
        for (task in tasks) {
            val id = task.str("id") ?: continue
            if (task.str("status") in active || now - (task.num("updated_at") ?: 0.0) < 30.0) {
                update(context, id, task)
            }
        }
    }

    private fun update(context: Context, id: String, task: JsonObject) {
        if (task.str("source") != "background" || task.str("origin_device") != "phone") return
        val state = task.str("status") ?: return
        val pending = state in active
        val title = task.str("instruction")?.take(140) ?: return
        val text = when {
            pending -> "Working in the background"
            state == "COMPLETED" -> task.str("spoken")?.takeIf { it.isNotBlank() } ?: "Task complete"
            state == "FAILED" -> task.str("spoken")?.takeIf { it.isNotBlank() } ?: task.str("error") ?: "Task failed"
            state == "CANCELLED" -> "Task cancelled"
            else -> return
        }
        val intent = Intent(context, MainActivity::class.java).setAction(OPEN_TASK).putExtra(TASK_ID, id)
        val notificationId = id.hashCode()
        val open = PendingIntent.getActivity(context, notificationId, intent,
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val notification = NotificationCompat.Builder(context, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_popup_reminder)
            .setContentTitle(title)
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setContentIntent(open)
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setOnlyAlertOnce(true)
            .setOngoing(pending)
            .setAutoCancel(!pending)
            .setProgress(0, 0, pending)
            .build()
        runCatching { NotificationManagerCompat.from(context).notify(id, notificationId, notification) }
    }
}
