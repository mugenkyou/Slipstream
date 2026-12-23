package ai.equal.companion.data

import ai.equal.companion.BuildConfig
import android.content.Context

class Prefs(context: Context) {
    private val sp = context.getSharedPreferences("equal", Context.MODE_PRIVATE)

    var server: String
        get() = sp.getString("server", BuildConfig.DEFAULT_SERVER)!!.trimEnd('/')
        set(v) = sp.edit().putString("server", v.trim().trimEnd('/')).apply()

    var token: String
        get() = sp.getString("token", "")!!
        set(v) = sp.edit().putString("token", v.trim()).apply()

    /** Speak results aloud with the cloud Indic voice (falls back to on-device TTS). */
    var speakReplies: Boolean
        get() = sp.getBoolean("speak", true)
        set(v) = sp.edit().putBoolean("speak", v).apply()

    /** The floating bubble over other apps: off until the user turns it on (and grants "Display over other apps"). */
    var bubble: Boolean
        get() = sp.getBoolean("bubble", false)
        set(v) = sp.edit().putBoolean("bubble", v).apply()

    /** Android only tells "never asked" from "refused for good" if we remember that we asked. */
    fun asked(permission: String) = sp.getBoolean("asked_$permission", false)
    fun setAsked(permission: String) = sp.edit().putBoolean("asked_$permission", true).apply()

    var lastSmsSync: Long
        get() = sp.getLong("last_sms_sync", 0L)
        set(v) = sp.edit().putLong("last_sms_sync", v).apply()

    var lastCallSync: Long
        get() = sp.getLong("last_call_sync", 0L)
        set(v) = sp.edit().putLong("last_call_sync", v).apply()
}
