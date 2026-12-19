package ai.equal.companion.device

import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat

/** Executes `device.reminder` events from the Reminder Agent: the reminder lives on the user's phone. */
object Reminders {
    const val CHANNEL = "reminders"

    fun createChannel(context: Context) {
        val nm = context.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CHANNEL, "Reminders", NotificationManager.IMPORTANCE_HIGH))
        nm.createNotificationChannel(NotificationChannel(TaskNotifications.CHANNEL, "Agent updates", NotificationManager.IMPORTANCE_DEFAULT))
    }

    fun schedule(context: Context, title: String, note: String, atMillis: Long) {
        val id = (title + atMillis).hashCode()
        val intent = Intent(context, ReminderReceiver::class.java).putExtra("title", title).putExtra("note", note).putExtra("id", id)
        val pi = PendingIntent.getBroadcast(context, id, intent, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val am = context.getSystemService(AlarmManager::class.java)
        am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, maxOf(atMillis, System.currentTimeMillis() + 5_000), pi)
    }

    fun notify(context: Context, id: Int, title: String, text: String, channel: String = CHANNEL) {
        val n = NotificationCompat.Builder(context, channel)
            .setSmallIcon(android.R.drawable.ic_popup_reminder)
            .setContentTitle(title)
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setAutoCancel(true)
            .build()
        runCatching { NotificationManagerCompat.from(context).notify(id, n) }
    }
}

class ReminderReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        Reminders.notify(context, intent.getIntExtra("id", 1), intent.getStringExtra("title") ?: "Reminder",
            intent.getStringExtra("note") ?: "")
    }
}
