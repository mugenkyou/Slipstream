package ai.equal.companion.voice

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.sqrt

/** Push-to-talk recorder: 16 kHz mono PCM16, returned as a WAV (what Saaras STT works best with). */
class Recorder(private val scope: CoroutineScope) {
    private val rate = 16000
    private var record: AudioRecord? = null
    private var job: Job? = null
    private val pcm = ByteArrayOutputStream()
    private val _level = MutableStateFlow(0f)
    val level: StateFlow<Float> = _level

    val isRecording get() = record != null

    @SuppressLint("MissingPermission")
    fun start() {
        if (record != null) return
        val min = AudioRecord.getMinBufferSize(rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        val r = AudioRecord(
            MediaRecorder.AudioSource.VOICE_RECOGNITION, rate, AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT, maxOf(min, rate)
        )
        synchronized(pcm) { pcm.reset() }
        r.startRecording()
        record = r
        job = scope.launch(Dispatchers.IO) {
            val buf = ShortArray(1600)
            while (isActive && record != null) {
                val n = r.read(buf, 0, buf.size)
                if (n <= 0) continue
                val bb = ByteBuffer.allocate(n * 2).order(ByteOrder.LITTLE_ENDIAN)
                var sum = 0.0
                for (i in 0 until n) {
                    bb.putShort(buf[i]); sum += buf[i] * buf[i].toDouble()
                }
                synchronized(pcm) { pcm.write(bb.array()) }
                _level.value = (sqrt(sum / n) / 6000.0).coerceIn(0.0, 1.0).toFloat()
                if (pcm.size() > rate * 2 * 60) break // 60 s cap
            }
        }
    }

    /** Stops and returns WAV bytes (null if nothing meaningful was captured). */
    fun stop(): ByteArray? {
        val r = record ?: return null
        record = null
        runCatching { r.stop() }
        r.release()
        job?.cancel()
        _level.value = 0f
        val data = synchronized(pcm) { pcm.toByteArray() }
        if (data.size < rate / 2) return null // < 0.25 s
        return wav(data)
    }

    private fun wav(data: ByteArray): ByteArray {
        val h = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN)
        h.put("RIFF".toByteArray()); h.putInt(36 + data.size); h.put("WAVE".toByteArray())
        h.put("fmt ".toByteArray()); h.putInt(16); h.putShort(1); h.putShort(1); h.putInt(rate)
        h.putInt(rate * 2); h.putShort(2); h.putShort(16)
        h.put("data".toByteArray()); h.putInt(data.size)
        return h.array() + data
    }
}
