package ai.equal.companion.data

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.jsonPrimitive

/** Lenient JSON access — the backend schema evolves faster than a typed client would. */
val JSON = Json { ignoreUnknownKeys = true; isLenient = true; explicitNulls = false }

fun JsonObject?.str(key: String): String? {
    val e = this?.get(key) ?: return null
    if (e is JsonNull) return null
    return if (e is JsonPrimitive) e.content else e.toString()
}

fun JsonObject?.obj(key: String): JsonObject? = this?.get(key) as? JsonObject
fun JsonObject?.arr(key: String): List<JsonElement> = (this?.get(key) as? JsonArray) ?: emptyList()
fun JsonObject?.objs(key: String): List<JsonObject> = arr(key).filterIsInstance<JsonObject>()
fun JsonObject?.num(key: String): Double? = (this?.get(key) as? JsonPrimitive)?.doubleOrNull
fun JsonObject?.bool(key: String): Boolean? = (this?.get(key) as? JsonPrimitive)?.booleanOrNull
fun JsonElement.asStr(): String = (this as? JsonPrimitive)?.content ?: toString()

fun jsonOf(vararg pairs: Pair<String, Any?>): JsonObject = JsonObject(pairs.associate { (k, v) -> k to toJson(v) })

fun toJson(v: Any?): JsonElement = when (v) {
    null -> JsonNull
    is JsonElement -> v
    is String -> JsonPrimitive(v)
    is Number -> JsonPrimitive(v)
    is Boolean -> JsonPrimitive(v)
    is Map<*, *> -> JsonObject(v.entries.associate { (k, x) -> k.toString() to toJson(x) })
    is Iterable<*> -> JsonArray(v.map { toJson(it) })
    else -> JsonPrimitive(v.toString())
}

fun JsonElement?.prim(): String? = (this as? JsonPrimitive)?.let { if (it is JsonNull) null else it.content }
fun JsonObject.withStr(key: String) = this[key]?.jsonPrimitive?.content
