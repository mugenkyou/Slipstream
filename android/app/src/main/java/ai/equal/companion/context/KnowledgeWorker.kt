package ai.equal.companion.context

import ai.equal.companion.EqualApp
import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import java.util.concurrent.TimeUnit

/**
 * Headless knowledge: every ~15 minutes (Android's minimum), with the app closed, pull new SMS, calls, calendar
 * events and contacts into memory. The backend drops OTPs/promos, quarantines injection attempts and turns bills,
 * deliveries and appointments into dated facts. Notifications stream separately via NotificationCatcher.
 */
class KnowledgeWorker(ctx: Context, params: WorkerParameters) : CoroutineWorker(ctx, params) {
    override suspend fun doWork(): Result {
        val app = EqualApp.instance
        return try {
            ContextSync(applicationContext, app.api, app.prefs).syncAll()
            Result.success()
        } catch (e: Exception) {
            Result.retry()
        }
    }

    companion object {
        private const val NAME = "slipstream-knowledge"

        fun schedule(context: Context) {
            val req = PeriodicWorkRequestBuilder<KnowledgeWorker>(15, TimeUnit.MINUTES)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .build()
            WorkManager.getInstance(context).enqueueUniquePeriodicWork(NAME, ExistingPeriodicWorkPolicy.KEEP, req)
        }
    }
}
