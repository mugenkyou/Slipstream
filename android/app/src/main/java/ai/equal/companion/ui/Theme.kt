package ai.equal.companion.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Article
import androidx.compose.material.icons.outlined.Email
import androidx.compose.material.icons.outlined.Language
import androidx.compose.material.icons.outlined.MarkEmailUnread
import androidx.compose.material.icons.outlined.Notifications
import androidx.compose.material.icons.outlined.Psychology
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material.icons.outlined.SmartToy
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.Typography
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

object C {
    // Same palette as the web app: white, black ink, soft grey lines (see web/src/styles.css)
    val Bg = Color(0xFFFFFFFF)
    val Surface = Color(0xFFFFFFFF)
    val Surface2 = Color(0xFFF4F4F5)
    val Slipstream = Color(0xFFECECEE)
    val Ink = Color(0xFF0A0A0A)
    val Muted = Color(0xFF6B6B6F)
    val Blue = Color(0xFF0A0A0A)         // the accent is black, as in the web app
    val Green = Color(0xFF1E8E5A)
    val Amber = Color(0xFFB7791F)
    val Red = Color(0xFFD32F2F)
    val Violet = Color(0xFF6B6B6F)
}

@Composable
fun SlipstreamTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = lightColorScheme(
            primary = C.Blue, onPrimary = Color.White, background = C.Bg, onBackground = C.Ink,
            surface = C.Surface, onSurface = C.Ink, surfaceVariant = C.Surface2, onSurfaceVariant = C.Muted,
            outline = C.Line, error = C.Red,
        ),
        typography = Typography(
            headlineSmall = TextStyle(fontFamily = androidx.compose.ui.text.font.FontFamily.Serif, fontSize = 26.sp, fontWeight = FontWeight.Medium),
            titleMedium = TextStyle(fontFamily = androidx.compose.ui.text.font.FontFamily.Serif, fontSize = 18.sp, fontWeight = FontWeight.Medium),
            bodyMedium = TextStyle(fontSize = 14.sp, lineHeight = 20.sp),
            bodySmall = TextStyle(fontSize = 12.sp, lineHeight = 16.sp),
            labelSmall = TextStyle(fontSize = 11.sp, fontWeight = FontWeight.Medium),
        ),
        content = content,
    )
}

fun statusColor(status: String?): Color = when (status) {
    "COMPLETED", "approved", "sent" -> C.Green
    "RUNNING", "PLANNING", "SYNTHESIZING" -> C.Blue
    "WAITING", "pending", "QUEUED", "CREATED" -> C.Amber
    "FAILED", "rejected", "expired" -> C.Red
    else -> C.Muted
}

fun statusLabel(status: String?): String = when (status) {
    "WAITING" -> "Needs you"
    "SYNTHESIZING" -> "Wrapping up"
    null -> ""
    else -> status.lowercase().replaceFirstChar { it.uppercase() }
}

fun roleIcon(role: String?): ImageVector = when (role) {
    "memory" -> Icons.Outlined.Psychology
    "research" -> Icons.Outlined.Search
    "browser" -> Icons.Outlined.Language
    "document" -> Icons.Outlined.Article
    "comms" -> Icons.Outlined.Email
    "email" -> Icons.Outlined.MarkEmailUnread
    "reminder" -> Icons.Outlined.Notifications
    else -> Icons.Outlined.SmartToy
}

fun roleName(role: String?): String = when (role) {
    "memory" -> "Memory agent"
    "research" -> "Research agent"
    "browser" -> "Computer agent"
    "document" -> "Document agent"
    "comms" -> "Messaging agent"
    "email" -> "Inbox agent"
    "reminder" -> "Reminder agent"
    else -> "Agent"
}

@Composable
fun StatusChip(status: String?, modifier: Modifier = Modifier) {
    val c = statusColor(status)
    Row(
        modifier.clip(RoundedCornerShape(50)).background(c.copy(alpha = 0.15f)).padding(horizontal = 8.dp, vertical = 3.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(Modifier.size(6.dp).clip(CircleShape).background(c))
        Spacer(Modifier.width(5.dp))
        Text(statusLabel(status), color = c, style = MaterialTheme.typography.labelSmall)
    }
}

@Composable
fun RoleBadge(role: String?, tint: Color = C.Blue) {
    Box(Modifier.size(34.dp).clip(RoundedCornerShape(10.dp)).background(tint.copy(alpha = 0.15f)), contentAlignment = Alignment.Center) {
        Icon(roleIcon(role), contentDescription = null, tint = tint, modifier = Modifier.size(19.dp))
    }
}

@Composable
fun Card(modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    Box(modifier.clip(RoundedCornerShape(16.dp)).background(C.Surface).padding(14.dp)) { content() }
}

/** Minimal markdown: headings, bullets, bold markers stripped. Enough for agent reports. */
@Composable
fun MarkdownText(md: String, modifier: Modifier = Modifier) {
    Column(modifier) {
        md.lines().forEach { raw ->
            val line = raw.replace("**", "").replace("__", "").trimEnd()
            when {
                line.isBlank() -> Spacer(Modifier.size(6.dp))
                line.startsWith("#") -> Text(line.trimStart('#', ' '), style = MaterialTheme.typography.titleMedium,
                    modifier = Modifier.padding(top = 6.dp, bottom = 2.dp))
                line.trimStart().startsWith("- ") || line.trimStart().startsWith("* ") ->
                    Row { Text("•  ", color = C.Muted); Text(line.trimStart().drop(2), style = MaterialTheme.typography.bodyMedium) }
                else -> Text(line, style = MaterialTheme.typography.bodyMedium)
            }
        }
    }
}
