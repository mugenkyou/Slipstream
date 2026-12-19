package ai.equal.companion.context

import ai.equal.companion.data.Api
import ai.equal.companion.data.Prefs
import ai.equal.companion.data.jsonOf
import ai.equal.companion.data.obj
import ai.equal.companion.data.num
import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.content.ContentUris
import android.provider.CalendarContract
import android.provider.CallLog
import android.provider.ContactsContract
import android.provider.Telephony
import androidx.core.content.ContextCompat
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonObject

/**
 * Pulls personal context from the phone (only what the user granted) and sends it to the backend, which
 * drops OTPs/promotions and turns bills, deliveries and appointments into memories.
 */
class ContextSync(private val context: Context, private val api: Api, private val prefs: Prefs) {

    private fun granted(p: String) = ContextCompat.checkSelfPermission(context, p) == PackageManager.PERMISSION_GRANTED

    data class Result(val contacts: Int, val sms: Int, val calls: Int, val facts: Int, val message: String)

    suspend fun syncAll(): Result = withContext(Dispatchers.IO) {
        val contacts = if (granted(Manifest.permission.READ_CONTACTS)) readContacts() else emptyList()
        val since30d = System.currentTimeMillis() - 30L * 86_400_000
        val sms = if (granted(Manifest.permission.READ_SMS)) readSms(maxOf(prefs.lastSmsSync, since30d)) else emptyList()
        val calls = if (granted(Manifest.permission.READ_CALL_LOG)) readCalls(maxOf(prefs.lastCallSync, since30d - 16L * 86_400_000)) else emptyList()
        val calendar = if (granted(Manifest.permission.READ_CALENDAR)) readCalendar() else emptyList()
        if (contacts.isEmpty() && sms.isEmpty() && calls.isEmpty() && calendar.isEmpty()) {
            return@withContext Result(0, 0, 0, 0, "Nothing new to sync (check permissions).")
        }
        val out = api.post("/api/v1/context/ingest",
            jsonOf("contacts" to contacts, "sms" to sms, "calls" to calls, "calendar" to calendar)) as JsonObject
        val now = System.currentTimeMillis()
        if (sms.isNotEmpty()) prefs.lastSmsSync = now
        if (calls.isNotEmpty()) prefs.lastCallSync = now
        val facts = out.obj("sms").num("stored_facts")?.toInt() ?: 0
        Result(contacts.size, sms.size, calls.size, facts,
            "Synced ${contacts.size} contacts, ${calls.size} calls, ${sms.size} SMS → $facts useful facts")
    }

    private fun readContacts(): List<Map<String, String>> {
        val out = LinkedHashMap<String, Map<String, String>>()
        context.contentResolver.query(
            ContactsContract.CommonDataKinds.Phone.CONTENT_URI,
            arrayOf(ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME, ContactsContract.CommonDataKinds.Phone.NUMBER),
            null, null, null
        )?.use { c ->
            while (c.moveToNext() && out.size < 1500) {
                val name = c.getString(0) ?: continue
                val phone = c.getString(1) ?: continue
                out.putIfAbsent(name, mapOf("name" to name, "phone" to phone))
            }
        }
        // attach emails where available
        context.contentResolver.query(
            ContactsContract.CommonDataKinds.Email.CONTENT_URI,
            arrayOf(ContactsContract.CommonDataKinds.Email.DISPLAY_NAME_PRIMARY, ContactsContract.CommonDataKinds.Email.ADDRESS),
            null, null, null
        )?.use { c ->
            while (c.moveToNext()) {
                val name = c.getString(0) ?: continue
                val mail = c.getString(1) ?: continue
                out[name]?.let { out[name] = it + ("email" to mail) }
            }
        }
        return out.values.toList()
    }

    /** Upcoming events (next 30 days) from every calendar on the phone, incl. synced Google calendars. */
    private fun readCalendar(): List<Map<String, Any?>> {
        val out = ArrayList<Map<String, Any?>>()
        val now = System.currentTimeMillis()
        val uri = CalendarContract.Instances.CONTENT_URI.buildUpon()
        ContentUris.appendId(uri, now - 86_400_000)
        ContentUris.appendId(uri, now + 30L * 86_400_000)
        context.contentResolver.query(
            uri.build(),
            arrayOf(CalendarContract.Instances.EVENT_ID, CalendarContract.Instances.TITLE, CalendarContract.Instances.BEGIN,
                CalendarContract.Instances.END, CalendarContract.Instances.EVENT_LOCATION),
            null, null, "${CalendarContract.Instances.BEGIN} ASC"
        )?.use { c ->
            while (c.moveToNext() && out.size < 200) {
                out += mapOf("id" to "${c.getLong(0)}-${c.getLong(2)}", "title" to (c.getString(1) ?: ""),
                    "start" to c.getLong(2), "end" to c.getLong(3), "location" to c.getString(4))
            }
        }
        return out
    }

    private fun readSms(since: Long): List<Map<String, Any>> {
        val out = ArrayList<Map<String, Any>>()
        context.contentResolver.query(
            Telephony.Sms.Inbox.CONTENT_URI,
            arrayOf(Telephony.Sms.ADDRESS, Telephony.Sms.BODY, Telephony.Sms.DATE),
            "${Telephony.Sms.DATE} > ?", arrayOf(since.toString()), "${Telephony.Sms.DATE} DESC"
        )?.use { c ->
            while (c.moveToNext() && out.size < 400) {
                out += mapOf("address" to (c.getString(0) ?: ""), "body" to (c.getString(1) ?: ""), "date" to c.getLong(2))
            }
        }
        return out
    }

    private fun readCalls(since: Long): List<Map<String, Any>> {
        val out = ArrayList<Map<String, Any>>()
        context.contentResolver.query(
            CallLog.Calls.CONTENT_URI,
            arrayOf(CallLog.Calls.NUMBER, CallLog.Calls.CACHED_NAME, CallLog.Calls.TYPE, CallLog.Calls.DATE, CallLog.Calls.DURATION),
            "${CallLog.Calls.DATE} > ?", arrayOf(since.toString()), "${CallLog.Calls.DATE} DESC"
        )?.use { c ->
            while (c.moveToNext() && out.size < 200) {
                val type = when (c.getInt(2)) {
                    CallLog.Calls.INCOMING_TYPE -> "incoming"
                    CallLog.Calls.OUTGOING_TYPE -> "outgoing"
                    CallLog.Calls.MISSED_TYPE -> "missed"
                    CallLog.Calls.REJECTED_TYPE -> "rejected"
                    else -> "other"
                }
                out += mapOf("number" to (c.getString(0) ?: ""), "name" to (c.getString(1) ?: ""), "type" to type,
                    "date" to c.getLong(3), "duration" to c.getLong(4))
            }
        }
        return out
    }
}
