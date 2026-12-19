package ai.equal.companion.ui

import ai.equal.companion.AppViewModel
import ai.equal.companion.data.arr
import ai.equal.companion.data.asStr
import ai.equal.companion.data.obj
import ai.equal.companion.data.objs
import ai.equal.companion.data.str
import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.outlined.AttachFile
import androidx.compose.material.icons.outlined.OpenInNew
import androidx.compose.material.icons.outlined.VolumeUp
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import coil.compose.AsyncImage
import kotlinx.serialization.json.JsonObject

private val ACTIVE = setOf("CREATED", "PLANNING", "RUNNING", "SYNTHESIZING")

@Composable
fun TaskScreen(vm: AppViewModel, taskId: String, onBack: () -> Unit, onOpenTask: (String) -> Unit) {
    val s by vm.ui.collectAsState()
    LaunchedEffect(taskId) { vm.loadTask(taskId) }
    val t = s.details[taskId]
    val ctx = LocalContext.current
    val status = t.str("status")
    val agents = t.objs("agents")
    val result = t.obj("result")
    val plan = t.obj("plan")
    val activity = s.activity[taskId].orEmpty()

    Column(Modifier.fillMaxSize().background(C.Bg)) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back", tint = C.Ink) }
            Text("Task", style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
            if (status in ACTIVE) TextButton(onClick = { vm.cancel(taskId) }) { Text("Cancel", color = C.Red) }
        }
        if (status in ACTIVE) LinearProgressIndicator(Modifier.fillMaxWidth(), color = C.Blue, trackColor = C.Surface)

        LazyColumn(Modifier.weight(1f).padding(horizontal = 16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            item {
                Spacer(Modifier.height(8.dp))
                Text(t.str("instruction") ?: "…", style = MaterialTheme.typography.headlineSmall)
                Spacer(Modifier.height(6.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    StatusChip(status)
                    plan.str("intent_english")?.let {
                        Spacer(Modifier.width(8.dp))
                        Text(it, color = C.Muted, style = MaterialTheme.typography.bodySmall, maxLines = 2,
                            overflow = TextOverflow.Ellipsis)
                    }
                }
                t.str("error")?.let { Text(it, color = C.Red, style = MaterialTheme.typography.bodySmall) }
            }

            if (result != null) item { ResultCard(vm, taskId, result, onOpenTask) }

            s.handoffs[taskId]?.let { h ->
                item {
                    Card(Modifier.fillMaxWidth()) {
                        Column {
                            Text("Ready to send — you tap send", style = MaterialTheme.typography.titleMedium)
                            Text(h.str("message").orEmpty(), style = MaterialTheme.typography.bodySmall, color = C.Muted,
                                maxLines = 4, overflow = TextOverflow.Ellipsis)
                            h.objs("handoffs").forEach { x ->
                                OutlinedButton(onClick = {
                                    runCatching { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(x.str("link")))) }
                                }, modifier = Modifier.padding(top = 6.dp)) { Text("Open for ${x.str("recipient")}") }
                            }
                        }
                    }
                }
            }

            if (agents.isNotEmpty()) item {
                val done = agents.count { it.str("status") == "COMPLETED" }
                Text("Agents · $done/${agents.size} done", style = MaterialTheme.typography.titleMedium)
            }
            items(agents, key = { it.str("id")!! }) { a -> AgentCard(vm, a, activity) }

            if (agents.isEmpty() && status in ACTIVE) item {
                Card(Modifier.fillMaxWidth()) { Text("Planning which agents to use…", color = C.Muted) }
            }

            if (activity.isNotEmpty()) item {
                Text("Activity", style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 4.dp))
            }
            items(activity.reversed().filter { it.str("type") !in setOf("agent.progress", "browser.screenshot") }.take(25)) { e ->
                Text("• " + describe(e), color = C.Muted, style = MaterialTheme.typography.bodySmall)
            }
            item { Spacer(Modifier.height(24.dp)) }
        }
    }
}

@Composable
private fun ResultCard(vm: AppViewModel, taskId: String, r: JsonObject, onOpenTask: (String) -> Unit) {
    val ctx = LocalContext.current
    Card(Modifier.fillMaxWidth()) {
        Column {
            Row(verticalAlignment = Alignment.Top) {
                Text(r.str("spoken").orEmpty(), style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
                IconButton(onClick = { vm.speakAgain(taskId) }) { Icon(Icons.Outlined.VolumeUp, "Speak", tint = C.Blue) }
            }
            r.str("details_markdown")?.takeIf { it.isNotBlank() && it != r.str("spoken") }?.let {
                Spacer(Modifier.height(6.dp)); MarkdownText(it)
            }
            val files = r.objs("artifacts")
            if (files.isNotEmpty()) {
                Spacer(Modifier.height(8.dp))
                files.forEach { f ->
                    Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(C.Surface2)
                        .clickable {
                            runCatching { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(vm.fileUrl(f.str("url")!!)))) }
                        }.padding(10.dp), verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Outlined.AttachFile, null, tint = C.Blue, modifier = Modifier.size(18.dp))
                        Spacer(Modifier.width(8.dp))
                        Text(f.str("name").orEmpty(), style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
                        Icon(Icons.Outlined.OpenInNew, null, tint = C.Muted, modifier = Modifier.size(16.dp))
                    }
                    Spacer(Modifier.height(6.dp))
                }
            }
            val follow = r.arr("follow_ups").map { it.asStr() }
            if (follow.isNotEmpty()) {
                Spacer(Modifier.height(6.dp))
                follow.forEach { f ->
                    Text("→ $f", color = C.Blue, style = MaterialTheme.typography.bodySmall,
                        modifier = Modifier.padding(vertical = 3.dp).clickable { vm.submit(f, "text", onOpenTask) })
                }
            }
        }
    }
}

@Composable
private fun AgentCard(vm: AppViewModel, a: JsonObject, activity: List<JsonObject>) {
    val s by vm.ui.collectAsState()
    val ctx = LocalContext.current
    val id = a.str("id")!!
    val role = a.str("role")
    val status = a.str("status")
    var open by remember { mutableStateOf(false) }
    val tint = statusColor(status)
    val frame = s.frames[id]
    val tools = activity.filter { it.str("agent_id") == id && it.str("type") == "tool.call" }

    Card(Modifier.fillMaxWidth().border(1.dp, if (status == "WAITING") C.Amber else C.Surface, RoundedCornerShape(16.dp))
        .clickable { open = !open }) {
        Column {
            Row(verticalAlignment = Alignment.CenterVertically) {
                RoleBadge(role, if (status == "RUNNING") C.Blue else tint)
                Spacer(Modifier.width(10.dp))
                Column(Modifier.weight(1f)) {
                    Text(a.str("title").orEmpty(), style = MaterialTheme.typography.titleMedium, maxLines = 1,
                        overflow = TextOverflow.Ellipsis)
                    Text(roleName(role), color = C.Muted, style = MaterialTheme.typography.bodySmall)
                }
                StatusChip(status)
            }
            val op = a.str("current_operation").orEmpty()
            if (op.isNotBlank()) {
                Spacer(Modifier.height(8.dp))
                Text(op, style = MaterialTheme.typography.bodySmall, color = if (status == "FAILED") C.Red else C.Ink,
                    maxLines = if (open) 12 else 2, overflow = TextOverflow.Ellipsis)
            }
            if (role == "browser" && frame != null) {
                Spacer(Modifier.height(8.dp))
                AsyncImage(model = vm.fileUrl(frame.url), contentDescription = "Live browser",
                    contentScale = ContentScale.Crop,
                    modifier = Modifier.fillMaxWidth().aspectRatio(16f / 10f).clip(RoundedCornerShape(10.dp)).background(C.Surface2))
                Text("Step ${frame.step} · ${frame.title.ifBlank { frame.pageUrl }}", color = C.Muted,
                    style = MaterialTheme.typography.bodySmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                s.liveViews[id]?.let { lv ->
                    TextButton(onClick = { runCatching { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(lv))) } }) {
                        Text("Watch live cloud browser")
                    }
                }
            }
            if (open) {
                a.str("error")?.let { Text("Error: $it", color = C.Red, style = MaterialTheme.typography.bodySmall) }
                if (tools.isNotEmpty()) {
                    Spacer(Modifier.height(6.dp))
                    Text("Tools used", style = MaterialTheme.typography.labelSmall, color = C.Muted)
                    tools.takeLast(8).forEach { e ->
                        val d = e.obj("data")
                        Text("${d.str("tool")} — ${d.str("input")?.take(80)} → ${d.str("output")?.take(80)}",
                            style = MaterialTheme.typography.bodySmall, color = C.Muted)
                    }
                }
                a.str("instruction")?.let {
                    Spacer(Modifier.height(4.dp))
                    Text("Assigned: $it", style = MaterialTheme.typography.bodySmall, color = C.Muted)
                }
            }
        }
    }
}

private fun describe(e: JsonObject): String {
    val d = e.obj("data")
    return when (e.str("type")) {
        "task.created" -> "Task received"
        "context.retrieved" -> "Pulled personal context (${d.arr("memories").size} relevant memories)"
        "plan.created" -> "Planned ${d.arr("steps").size} agent steps"
        "plan.fallback" -> "Model unavailable — using a basic plan"
        "agent.created" -> "Spawned ${roleName(d.str("role"))}: ${d.str("title")}"
        "agent.status" -> "${roleName(e.str("actor"))} → ${statusLabel(d.str("status"))}"
        "agent.error" -> "${roleName(e.str("actor"))} error: ${d.str("error")?.take(80)}"
        "tool.call" -> "${d.str("tool")}: ${d.str("output")?.take(70)}"
        "approval.requested" -> "Asked you: ${d.str("title")}"
        "approval.decided" -> if (d.str("approved") == "true") "You approved" else "You declined"
        "artifact.created" -> "Created ${d.str("name")}"
        "comms.sent" -> "Email sent to ${d.arr("to").joinToString { it.asStr() }}"
        "comms.handoff" -> "Message ready for you to send"
        "device.reminder" -> "Reminder: ${d.str("title")}"
        "memory.proposed" -> "Suggested memory: ${d.str("content")?.take(60)}"
        "task.status" -> "Task ${statusLabel(d.str("status"))}"
        "task.completed" -> "Done"
        else -> e.str("type").orEmpty()
    }
}
