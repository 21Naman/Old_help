package com.rakshak.phone.ui

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.text.format.DateFormat
import android.widget.Toast
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.rakshak.phone.data.PhoneStatus
import com.rakshak.phone.data.SentEvent
import kotlinx.coroutines.launch
import java.util.Date

// English while developing. Set to true for Hindi.
private const val HINDI = false

private fun t(en: String, hi: String) = if (HINDI) hi else en

// Same goal as the server's default (ally/proactive/home.py).
private const val STEP_GOAL = 3000

@Composable
fun HomeScreen(
    webUrl: String,
    onStartProtection: () -> Unit,
    onOpenSettings: () -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val running by PhoneStatus.serviceRunning.collectAsStateWithLifecycle()
    val lastEvent by PhoneStatus.lastEvent.collectAsStateWithLifecycle()
    var sending by remember { mutableStateOf<String?>(null) }

    fun send(kind: String, sentText: String) {
        if (sending != null) return
        sending = kind
        scope.launch {
            val ok = PhoneStatus.send(context, kind)
            sending = null
            val msg = if (ok) sentText else t("Could not send. Check the internet and press again.", "नहीं भेज पाई। इंटरनेट देखकर फिर दबाइए।")
            Toast.makeText(context, msg, Toast.LENGTH_LONG).show()
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .safeDrawingPadding()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                "Suraksha",
                style = MaterialTheme.typography.headlineMedium,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.weight(1f),
            )
            IconButton(onClick = onOpenSettings) {
                Icon(Icons.Filled.Settings, contentDescription = "Settings")
            }
        }

        StatusCard(running = running, lastEvent = lastEvent, onStartProtection = onStartProtection)

        StepsCard()

        Button(
            onClick = { send("im_okay", t("Sent: you're okay", "भेज दिया: आप ठीक हैं")) },
            enabled = sending == null,
            modifier = Modifier.fillMaxWidth().height(140.dp),
            shape = MaterialTheme.shapes.extraLarge,
        ) {
            Text(if (sending == "im_okay") t("Sending…", "भेज रही हूँ…") else t("I'm okay", "मैं ठीक हूँ"), fontSize = 36.sp, fontWeight = FontWeight.Bold)
        }

        Button(
            onClick = { send("help", t("Asking your family for help.", "घरवालों को बुला रही हूँ।")) },
            enabled = sending == null,
            modifier = Modifier.fillMaxWidth().height(96.dp),
            shape = MaterialTheme.shapes.extraLarge,
            colors = ButtonDefaults.buttonColors(
                containerColor = MaterialTheme.colorScheme.error,
                contentColor = MaterialTheme.colorScheme.onError,
            ),
        ) {
            Text(if (sending == "help") t("Sending…", "भेज रही हूँ…") else t("I need help", "मदद चाहिए"), fontSize = 30.sp, fontWeight = FontWeight.Bold)
        }

        OutlinedButton(
            onClick = { openParentPage(context, webUrl) },
            modifier = Modifier.fillMaxWidth().height(72.dp),
            shape = MaterialTheme.shapes.extraLarge,
        ) {
            Text(t("Talk", "बात करें"), fontSize = 26.sp)
        }

        Spacer(Modifier.height(8.dp))
    }
}

@Composable
private fun StepsCard() {
    val steps by PhoneStatus.steps.collectAsStateWithLifecycle()
    val count = steps ?: 0
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(
                t("Steps today: $count of $STEP_GOAL", "आज के कदम: $count / $STEP_GOAL"),
                style = MaterialTheme.typography.titleLarge,
            )
            LinearProgressIndicator(
                progress = { (count.toFloat() / STEP_GOAL).coerceAtMost(1f) },
                modifier = Modifier.fillMaxWidth().height(12.dp),
            )
            if (count >= STEP_GOAL) Text(t("Today's goal is done.", "आज का लक्ष्य पूरा हुआ।"), fontSize = 18.sp)
        }
    }
}

@Composable
private fun StatusCard(running: Boolean, lastEvent: SentEvent?, onStartProtection: () -> Unit) {
    val context = LocalContext.current
    Card(modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(
                if (running) t("Protection is on", "सुरक्षा चालू है") else t("Protection is off", "सुरक्षा बंद है"),
                style = MaterialTheme.typography.titleLarge,
                color = if (running) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.error,
            )
            if (!running) {
                TextButton(onClick = onStartProtection) { Text(t("Turn on", "चालू करें"), fontSize = 18.sp) }
            }
        }
    }
}

private fun openParentPage(context: Context, webUrl: String) {
    if (webUrl.isBlank()) {
        Toast.makeText(context, "Add the web address in Settings first.", Toast.LENGTH_LONG).show()
        return
    }
    try {
        context.startActivity(
            Intent(Intent.ACTION_VIEW, Uri.parse(webUrl.trimEnd('/') + "/parent"))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
        )
    } catch (e: ActivityNotFoundException) {
        Toast.makeText(context, "No browser found on this phone.", Toast.LENGTH_LONG).show()
    }
}

private fun labelFor(kind: String): String = when (kind) {
    "wake" -> "good morning"
    "help" -> "help alert"
    "fall" -> "fall alert"
    "im_okay" -> "I'm okay"
    "activity" -> "steps"
    else -> kind
}
