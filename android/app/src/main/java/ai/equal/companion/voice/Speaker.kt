package ai.equal.companion.voice

import ai.equal.companion.data.Api
import android.content.Context
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.util.Locale
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * Speaks replies (Sarvam Bulbul via the backend, falling back to on-device TextToSpeech) and publishes a live
 * mouth-openness signal so the mascot lip-syncs to the actual audio being played.
 */
class Speaker(private val context: Context, private val api: Api) {
    private var player: MediaPlayer? = null
    private var tts: TextToSpeech? = null
    private var ttsReady = false
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private var lipJob: Job? = null

    private val _speaking = MutableStateFlow(false)
    val speaking: StateFlow<Boolean> = _speaking
    private val _mouth = MutableStateFlow(0f)          // 0..1, updated ~25x per second while speaking
    val mouth: StateFlow<Float> = _mouth

    init {
        tts = TextToSpeech(context) { status -> ttsReady = status == TextToSpeech.SUCCESS }
        tts?.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(id: String?) { scope.launch { startSyntheticLips() } }
            override fun onDone(id: String?) { scope.launch { stopLips() } }
            @Deprecated("Deprecated in Java") override fun onError(id: String?) { scope.launch { stopLips() } }
        })
    }

    suspend fun speak(text: String, language: String) {
        stop()
        try {
            val wav = api.speak(text, language)
            val envelope = envelope(wav)
            val f = File(context.cacheDir, "reply.wav").apply { writeBytes(wav) }
            player = MediaPlayer().apply {
                setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ASSISTANT)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                setDataSource(f.absolutePath)
                setOnCompletionListener { stopLips() }
                prepare()
                start()
            }
            startEnvelopeLips(envelope)
        } catch (e: Exception) {
            speakOnDevice(text, language)
        }
    }

    /** Loudness every 40 ms from the WAV we are about to play (16-bit PCM). */
    private fun envelope(wav: ByteArray): FloatArray {
        if (wav.size < 44) return FloatArray(0)
        val bb = ByteBuffer.wrap(wav).order(ByteOrder.LITTLE_ENDIAN)
        val rate = bb.getInt(24).coerceAtLeast(8000)
        val channels = bb.getShort(22).toInt().coerceAtLeast(1)
        var dataStart = 12
        var dataLen = wav.size - 44
        while (dataStart + 8 <= wav.size) {   // walk RIFF chunks to find "data"
            val id = String(wav, dataStart, 4)
            val len = bb.getInt(dataStart + 4)
            if (id == "data") { dataLen = minOf(len, wav.size - dataStart - 8); dataStart += 8; break }
            dataStart += 8 + len
        }
        val samplesPerWin = rate * channels / 25
        val n = dataLen / 2
        val out = FloatArray(n / samplesPerWin + 1)
        var peak = 1f
        for (w in out.indices) {
            var sum = 0.0
            var cnt = 0
            var i = w * samplesPerWin
            while (i < minOf(n, (w + 1) * samplesPerWin)) {
                val s = bb.getShort(dataStart + i * 2).toDouble(); sum += s * s; cnt++; i++
            }
            out[w] = if (cnt > 0) sqrt(sum / cnt).toFloat() else 0f
            if (out[w] > peak) peak = out[w]
        }
        for (w in out.indices) out[w] = (out[w] / peak).coerceIn(0f, 1f)
        return out
    }

    private fun startEnvelopeLips(env: FloatArray) {
        lipJob?.cancel()
        _speaking.value = true
        lipJob = scope.launch {
            while (isActive) {
                val p = player ?: break
                val pos = runCatching { p.currentPosition }.getOrDefault(0)
                val idx = pos / 40
                _mouth.value = if (idx in env.indices) env[idx] else 0f
                if (!runCatching { p.isPlaying }.getOrDefault(false) && pos > 0) break
                delay(33)
            }
            stopLips()
        }
    }

    /** On-device TTS gives no audio buffer: animate a natural-looking syllable rhythm instead. */
    private fun startSyntheticLips() {
        lipJob?.cancel()
        _speaking.value = true
        lipJob = scope.launch {
            var t = 0f
            while (isActive) {
                t += 0.033f
                val v = (0.55f + 0.45f * sin(t * 13f)) * (0.6f + 0.4f * sin(t * 3.1f))
                _mouth.value = v.coerceIn(0f, 1f)
                delay(33)
            }
        }
    }

    private fun stopLips() {
        lipJob?.cancel()
        _mouth.value = 0f
        _speaking.value = false
    }

    private fun speakOnDevice(text: String, language: String) {
        val t = tts ?: return
        if (!ttsReady) return
        val loc = Locale.forLanguageTag(language)
        if (t.isLanguageAvailable(loc) >= TextToSpeech.LANG_AVAILABLE) t.language = loc
        t.speak(text, TextToSpeech.QUEUE_FLUSH, null, "reply")
    }

    fun stop() {
        player?.runCatching { stop(); release() }
        player = null
        tts?.stop()
        stopLips()
    }

    fun shutdown() {
        stop()
        tts?.shutdown()
    }
}
