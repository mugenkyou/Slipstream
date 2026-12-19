package ai.equal.companion.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import java.io.IOException
import java.net.URLEncoder
import java.util.concurrent.TimeUnit

class ApiError(message: String, val code: Int = 0) : IOException(message)

class Api(private val prefs: Prefs) {
    val http: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(90, TimeUnit.SECONDS)
        .writeTimeout(60, TimeUnit.SECONDS)
        .pingInterval(25, TimeUnit.SECONDS)
        .build()

    private val jsonType = "application/json; charset=utf-8".toMediaType()

    fun url(path: String): String = if (path.startsWith("http")) path else prefs.server + path

    /** Absolute, authenticated URL for artifacts (screenshots, decks). */
    fun fileUrl(path: String): String {
        val u = url(path)
        if (prefs.token.isEmpty()) return u
        return u + (if ("?" in u) "&" else "?") + "token=" + URLEncoder.encode(prefs.token, "UTF-8")
    }

    private fun req(path: String) = Request.Builder().url(url(path)).apply {
        header("X-Equal-Device", "phone")   // one session across devices; the agent knows you're on the phone
        if (prefs.token.isNotEmpty()) header("X-Equal-Token", prefs.token)
    }

    private fun Response.bodyOrThrow(): String {
        val text = body?.string().orEmpty()
        if (!isSuccessful) {
            val detail = runCatching { (JSON.parseToJsonElement(text) as JsonObject).str("detail") }.getOrNull()
            throw ApiError(detail ?: "HTTP $code", code)
        }
        return text
    }

    suspend fun get(path: String): JsonElement = withContext(Dispatchers.IO) {
        http.newCall(req(path).get().build()).execute().use { JSON.parseToJsonElement(it.bodyOrThrow()) }
    }

    suspend fun post(path: String, body: JsonObject = JsonObject(emptyMap())): JsonElement = withContext(Dispatchers.IO) {
        val rb = body.toString().toRequestBody(jsonType)
        http.newCall(req(path).post(rb).build()).execute().use { JSON.parseToJsonElement(it.bodyOrThrow().ifEmpty { "{}" }) }
    }

    suspend fun put(path: String, body: JsonObject): JsonElement = withContext(Dispatchers.IO) {
        http.newCall(req(path).put(body.toString().toRequestBody(jsonType)).build()).execute()
            .use { JSON.parseToJsonElement(it.bodyOrThrow()) }
    }

    suspend fun delete(path: String): JsonElement = withContext(Dispatchers.IO) {
        http.newCall(req(path).delete().build()).execute().use { JSON.parseToJsonElement(it.bodyOrThrow()) }
    }

    suspend fun transcribe(wav: ByteArray, language: String? = null): JsonObject = withContext(Dispatchers.IO) {
        val form = MultipartBody.Builder().setType(MultipartBody.FORM)
            .addFormDataPart("audio", "speech.wav", wav.toRequestBody("audio/wav".toMediaType()))
            .apply { if (language != null) addFormDataPart("language", language) }
            .build()
        http.newCall(req("/api/v1/voice/transcribe").post(form).build()).execute()
            .use { JSON.parseToJsonElement(it.bodyOrThrow()) as JsonObject }
    }

    suspend fun speak(text: String, language: String): ByteArray = withContext(Dispatchers.IO) {
        val body = jsonOf("text" to text, "language" to language).toString().toRequestBody(jsonType)
        http.newCall(req("/api/v1/voice/speak").post(body).build()).execute().use { r ->
            if (!r.isSuccessful) throw ApiError("TTS HTTP ${r.code}", r.code)
            r.body!!.bytes()
        }
    }

    suspend fun download(path: String): ByteArray = withContext(Dispatchers.IO) {
        http.newCall(req(path).get().build()).execute().use { r ->
            if (!r.isSuccessful) throw ApiError("HTTP ${r.code}", r.code)
            r.body!!.bytes()
        }
    }

    /** Live event stream (all tasks). Emits parsed events; closes the flow on failure so callers can reconnect. */
    fun events(): Flow<JsonObject> = callbackFlow {
        val wsUrl = url("/api/v1/stream").replaceFirst("http", "ws") +
            (if (prefs.token.isNotEmpty()) "?token=" + URLEncoder.encode(prefs.token, "UTF-8") else "")
        val ws = http.newWebSocket(Request.Builder().url(wsUrl).build(), object : WebSocketListener() {
            override fun onMessage(webSocket: WebSocket, text: String) {
                runCatching { JSON.parseToJsonElement(text) as JsonObject }.getOrNull()?.let { trySend(it) }
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                close(t)
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                close()
            }
        })
        awaitClose { ws.cancel() }
    }
}
