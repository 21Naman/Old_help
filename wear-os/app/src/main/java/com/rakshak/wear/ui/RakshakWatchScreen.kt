package com.rakshak.wear.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.wear.compose.material.Button
import androidx.wear.compose.material.ButtonDefaults
import androidx.wear.compose.material.MaterialTheme
import androidx.wear.compose.material.Text
import com.rakshak.wear.WatchUiState

/**
 * A mic and Help, with one line saying what is happening. While an alert is on, the mic gives way to
 * "I'm okay" so she can stop it. Long press on the name runs a test fall.
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun RakshakWatchScreen(
    state: WatchUiState,
    onHelp: () -> Unit,
    onImOkay: () -> Unit,
    onTestFall: () -> Unit,
    onMic: () -> Unit,
) {
    val status = state.status.ifBlank {
        when (state.connected) {
            null -> "Connecting…"
            true -> "Watching out for you"
            false -> "Not connected"
        }
    }
    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(if (state.alert) Color(0xFF3A1410) else Color(0xFF1F2622))
            .padding(horizontal = 28.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(
            text = "Suraksha",
            style = MaterialTheme.typography.caption1,
            color = Color(0xFFCFD9D4),
            modifier = Modifier.combinedClickable(onClick = {}, onLongClick = onTestFall).padding(horizontal = 12.dp),
        )
        Text(
            text = state.said.ifBlank { status },
            style = MaterialTheme.typography.caption1,
            color = if (state.connected == false && !state.alert) Color(0xFFE5B567) else Color.White,
            textAlign = TextAlign.Center,
            maxLines = if (state.alert) 3 else 2,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.padding(top = 2.dp),
        )
        if (state.alert && state.recording) {
            Text("Listening…", style = MaterialTheme.typography.caption2, color = Color(0xFFE5B567))
        }
        Spacer(modifier = Modifier.height(6.dp))
        if (state.alert) {
            Big("I'm okay", Color(0xFF3A684F), onImOkay)
        } else {
            MicButton(listening = state.recording, small = state.said.isNotBlank(), onClick = onMic)
            Spacer(modifier = Modifier.height(6.dp))
            Big("Help", Color(0xFFA23F34), onHelp)
        }
    }
}

/** A round mic, drawn here so no icon library is needed. Amber while it is listening. */
@Composable
private fun MicButton(listening: Boolean, small: Boolean, onClick: () -> Unit) {
    Button(
        onClick = onClick,
        colors = ButtonDefaults.buttonColors(backgroundColor = if (listening) Color(0xFFB7791F) else Color(0xFF3A684F)),
        modifier = Modifier.size(if (small) 52.dp else 68.dp).semantics { contentDescription = if (listening) "Send" else "Speak" },
    ) {
        Canvas(Modifier.size(if (small) 28.dp else 34.dp)) {
            val w = size.width
            val line = Stroke(width = w * 0.09f, cap = StrokeCap.Round)
            drawRoundRect(Color.White, Offset(w * 0.34f, w * 0.04f), Size(w * 0.32f, w * 0.54f), CornerRadius(w * 0.16f))
            drawArc(Color.White, 0f, 180f, false, Offset(w * 0.2f, w * 0.14f), Size(w * 0.6f, w * 0.6f), style = line)
            drawLine(Color.White, Offset(w * 0.5f, w * 0.74f), Offset(w * 0.5f, w * 0.94f), line.width, StrokeCap.Round)
            drawLine(Color.White, Offset(w * 0.34f, w * 0.94f), Offset(w * 0.66f, w * 0.94f), line.width, StrokeCap.Round)
        }
    }
}

@Composable
private fun Big(label: String, color: Color, onClick: () -> Unit) {
    Button(
        onClick = onClick,
        colors = ButtonDefaults.buttonColors(backgroundColor = color, contentColor = Color.White),
        modifier = Modifier.fillMaxWidth().height(46.dp),
    ) {
        Text(label)
    }
}
