package ai.equal.companion.voice

import ai.equal.companion.data.Api
import ai.equal.companion.data.str
import android.content.Context
import io.livekit.android.LiveKit
import io.livekit.android.room.Room
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject

/** A live voice call with the Slipstream voice agent over the self-hosted LiveKit server (native WebRTC). */
class LiveCall(private val context: Context, private val api: Api, private val scope: CoroutineScope) {
    private var room: Room? = null
    private var meter: Job? = null
    val active get() = room != null

    /** onLevels(me, agent) is called ~12x per second so the UI can follow who is speaking. */
    fun start(onLevels: (Float, Float) -> Unit, onState: (String) -> Unit) {
        if (room != null) return
        scope.launch {
            try {
                onState("connecting")
                val tk = api.get("/api/v1/voice/token?device=phone") as JsonObject
                val r = LiveKit.create(context.applicationContext)
                room = r
                r.connect(tk.str("url")!!, tk.str("token")!!)
                r.localParticipant.setMicrophoneEnabled(true)
                onState("live")
                meter = scope.launch {
                    while (isActive) {
                        val me = r.localParticipant.audioLevel
                        val agent = r.remoteParticipants.values.maxOfOrNull { it.audioLevel } ?: 0f
                        onLevels(me, agent)
                        delay(80)
                    }
                }
            } catch (e: Exception) {
                stop()
                onState("error:" + (e.message ?: "couldn't connect"))
            }
        }
    }

    fun stop() {
        meter?.cancel()
        meter = null
        room?.disconnect()
        room?.release()
        room = null
    }
}
