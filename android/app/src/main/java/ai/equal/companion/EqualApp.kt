package ai.equal.companion

import ai.equal.companion.data.Api
import ai.equal.companion.data.Prefs
import ai.equal.companion.device.Reminders
import android.app.Application

class EqualApp : Application() {
    lateinit var prefs: Prefs
    lateinit var api: Api

    override fun onCreate() {
        super.onCreate()
        instance = this
        prefs = Prefs(this)
        api = Api(prefs)
        Reminders.createChannel(this)
        ai.equal.companion.context.KnowledgeWorker.schedule(this)
    }

    companion object {
        lateinit var instance: EqualApp
            private set
    }
}
