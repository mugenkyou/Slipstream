package ai.equal.companion.ui

import ai.equal.companion.AppViewModel
import ai.equal.companion.data.bool
import ai.equal.companion.data.obj
import ai.equal.companion.data.objs
import ai.equal.companion.data.str
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import kotlinx.serialization.json.JsonObject

/** Shows the oldest pending approval / placeholder from any task. Decisions go straight to the backend gate. */
@Composable
fun PendingInput(vm: AppViewModel, pending: List<JsonObject>) {
    val a = pending.lastOrNull() ?: return   // list is newest-first; answer oldest first
    val id = a.str("id")!!
    Dialog(onDismissRequest = {}, properties = DialogProperties(usePlatformDefaultWidth = false, dismissOnClickOutside = false)) {
        Column(
            Modifier.fillMaxWidth().padding(14.dp).clip(RoundedCornerShape(22.dp)).background(C.Surface)
                .padding(18.dp).heightIn(max = 620.dp).verticalScroll(rememberScrollState())
        ) {
            if (a.str("kind") == "clarification") Placeholder(vm, id, a) else Approval(vm, id, a)
            if (pending.size > 1) {
                Spacer(Modifier.height(8.dp))
                Text("${pending.size - 1} more waiting", color = C.Muted, style = MaterialTheme.typography.bodySmall)
            }
        }
    }
}

@Composable
private fun Placeholder(vm: AppViewModel, id: String, a: JsonObject) {
    val p = a.obj("payload")
    val options = a.objs("options")
    val allowCustom = p.bool("allow_custom") == true
    var typed by remember(id) { mutableStateOf("") }
    val kb = when (p.str("input_type")) {
        "email" -> KeyboardType.Email
        "phone" -> KeyboardType.Phone
        else -> KeyboardType.Text
    }
    Text("Quick question", color = C.Amber, style = MaterialTheme.typography.labelSmall)
    Spacer(Modifier.height(4.dp))
    Text(a.str("title").orEmpty(), style = MaterialTheme.typography.headlineSmall)
    Spacer(Modifier.height(12.dp))
    options.forEach { o ->
        Column(
            Modifier.fillMaxWidth().padding(vertical = 4.dp).clip(RoundedCornerShape(14.dp))
                .border(1.dp, C.Line, RoundedCornerShape(14.dp))
                .clickable { vm.decide(id, true, choice = o.str("id")) }.padding(14.dp)
        ) {
            Text(o.str("label").orEmpty(), style = MaterialTheme.typography.titleMedium)
            o.str("detail")?.takeIf { it.isNotBlank() }?.let { Text(it, color = C.Muted, style = MaterialTheme.typography.bodySmall) }
        }
    }
    if (allowCustom) {
        Spacer(Modifier.height(8.dp))
        OutlinedTextField(
            value = typed, onValueChange = { typed = it }, modifier = Modifier.fillMaxWidth(),
            placeholder = { Text(p.str("placeholder") ?: "Type it") }, singleLine = true,
            keyboardOptions = KeyboardOptions(keyboardType = kb), colors = fieldColors(),
        )
    }
    Spacer(Modifier.height(12.dp))
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
        OutlinedButton(onClick = { vm.decide(id, false) }) { Text("Skip") }
        if (allowCustom) {
            Spacer(Modifier.width(8.dp))
            Button(onClick = { vm.decide(id, true, payload = mapOf("value" to typed.trim())) }, enabled = typed.isNotBlank()) {
                Text("Use this")
            }
        }
    }
}

@Composable
private fun Approval(vm: AppViewModel, id: String, a: JsonObject) {
    val p = a.obj("payload")
    val risk = a.str("risk")
    val isMessage = a.str("action_type")?.startsWith("message.") == true
    var subject by remember(id) { mutableStateOf(p.str("subject").orEmpty()) }
    var message by remember(id) { mutableStateOf(p.str("message").orEmpty()) }

    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(if (risk == "high") "NEEDS YOUR APPROVAL" else "Please confirm",
            color = if (risk == "high") C.Red else C.Amber, style = MaterialTheme.typography.labelSmall)
    }
    Spacer(Modifier.height(4.dp))
    Text(a.str("title").orEmpty(), style = MaterialTheme.typography.headlineSmall)
    a.str("target")?.takeIf { it.isNotBlank() }?.let {
        Spacer(Modifier.height(6.dp))
        Text(if (isMessage) "To: $it" else it, color = C.Muted, style = MaterialTheme.typography.bodyMedium)
    }
    Spacer(Modifier.height(12.dp))
    if (isMessage) {
        if (p.str("channel") == "email") {
            OutlinedTextField(subject, { subject = it }, label = { Text("Subject") }, modifier = Modifier.fillMaxWidth(),
                singleLine = true, colors = fieldColors())
            Spacer(Modifier.height(8.dp))
        }
        OutlinedTextField(message, { message = it }, label = { Text("Message") }, modifier = Modifier.fillMaxWidth(),
            minLines = 4, maxLines = 12, colors = fieldColors())
        val files = p.objs("attachments")
        if (files.isNotEmpty()) {
            Spacer(Modifier.height(6.dp))
            Text("Attachments: " + files.joinToString { it.str("name").orEmpty() }, color = C.Muted,
                style = MaterialTheme.typography.bodySmall)
        }
    } else {
        p.str("element")?.let { Text("Button: “$it”", style = MaterialTheme.typography.bodyMedium) }
        p.str("reason")?.let { Text("Why: $it", color = C.Muted, style = MaterialTheme.typography.bodySmall) }
    }
    Spacer(Modifier.height(14.dp))
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
        OutlinedButton(onClick = { vm.decide(id, false) }) { Text("Don't send") }
        Spacer(Modifier.width(8.dp))
        Button(
            onClick = {
                vm.decide(id, true, payload = if (isMessage) mapOf("subject" to subject, "message" to message) else null)
            },
            colors = ButtonDefaults.buttonColors(containerColor = if (risk == "high") C.Green else C.Blue),
        ) { Text(if (isMessage) "Approve & send" else "Approve") }
    }
}
