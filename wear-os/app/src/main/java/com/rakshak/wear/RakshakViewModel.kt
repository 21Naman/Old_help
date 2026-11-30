package com.rakshak.wear

import android.app.Application
import android.util.Log
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.rakshak.wear.audio.AudioBridge
import com.rakshak.wear.data.AllyHttp
import com.rakshak.wear.health.FallDetector
import com.rakshak.wear.health.GetupStreamer
import com.rakshak.wear.health.WakeDetector
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONObject
import java.util.concurrent.atomic.AtomicBoolean

data class WatchUiState(
    /** null until the first check. */
    val connected: Boolean? = null,
    /** A fall or her Help press is being handled. */
    val alert: Boolean = false,
    val status: String = "",
    val said: String = "",
    val recording: Boolean = false,
)

/**
 * The watch talks to the Suraksha backend only, over HTTP: it reports movement and falls, speaks what
 * the backend says and records her answer. Every spoken line comes from the backend.
 */
class RakshakViewModel(app: Application) : AndroidViewModel(app) {
    private val allyHttp = AllyHttp()
    private val audio = AudioBridge(app)

    private val getup = GetupStreamer(app, allyHttp, viewModelScope)
    private val fallDetector = FallDetector(
        app,
        onFallDetected = { viewModelScope.launch { onFall() } },
        onDropDetected = {
            viewModelScope.launch(Dispatchers.IO) { allyHttp.postEvent("drop", mapOf("dropped" to true)) }
        },
    )
    private val wakeDetector = WakeDetector(app) {
        viewModelScope.launch(Dispatchers.IO) { allyHttp.postWatch("wake") }
    }

    private val started = AtomicBoolean(false)
    private var alertJob: Job? = null
    private var talkJob: Job? = null
    private var sendNow = CompletableDeferred<Unit>()

    private val _uiState = MutableStateFlow(WatchUiState())
    val uiState: StateFlow<WatchUiState> = _uiState.asStateFlow()

    fun connect() {
        if (!started.compareAndSet(false, true)) return
        fallDetector.start()
        getup.start()
        wakeDetector.start()
        viewModelScope.launch {
            while (true) {
                val ok = withContext(Dispatchers.IO) { allyHttp.reachable() }
                _uiState.update { it.copy(connected = ok) }
                delay(if (ok) CHECK_MS else RETRY_MS)
            }
        }
    }

    override fun onCleared() {
        fallDetector.stop()
        getup.stop()
        wakeDetector.stop()
        if (_uiState.value.recording) audio.stopRecordingToWavBase64()
        started.set(false)
        super.onCleared()
    }

    /**
     * The mic: the same companion as on her screen (reminders, "ask my son to call", messages).
     * Tap to speak, tap again to send; it sends by itself after a few seconds.
     */
    fun mic() {
        if (_uiState.value.alert) return
        if (talkJob?.isActive == true) {
            sendNow.complete(Unit) // a second tap ends the recording; ignored once it is being sent
            return
        }
        sendNow = CompletableDeferred()
        talkJob = viewModelScope.launch {
            if (!audio.startRecording()) {
                _uiState.update { it.copy(status = "Microphone not available", said = "") }
                return@launch
            }
            _uiState.update { it.copy(recording = true, status = "Listening…", said = "") }
            withTimeoutOrNull(TALK_MS) { sendNow.await() }
            val wav = stopListening()
            _uiState.update { it.copy(status = "Thinking…") }
            val reply = wav?.let { withContext(Dispatchers.IO) { allyHttp.deviceAnswer(it) } }
            if (reply == null) {
                _uiState.update { it.copy(status = "Could not send. Try again.") }
            } else {
                speak(reply)
                if (reply.optBoolean("escalated")) { // she asked for help in words
                    startAlert("Calling your family…")
                    alertJob = viewModelScope.launch { stayWithHer() }
                    return@launch
                }
            }
            delay(SHOW_REPLY_MS)
            _uiState.update { it.copy(status = "", said = "") }
        }
    }

    /** A fall or Help always wins over a chat: stop it and free the microphone. */
    private fun cancelTalk() {
        talkJob?.cancel()
        if (_uiState.value.recording) {
            audio.stopRecordingToWavBase64()
            _uiState.update { it.copy(recording = false) }
        }
    }

    /** "I'm okay": ends whatever is happening and tells the backend. */
    fun imOkay() {
        alertJob?.cancel()
        viewModelScope.launch {
            stopListening()
            val sent = withContext(Dispatchers.IO) { allyHttp.imOkay() }
            endAlert(if (sent) "Told your family you are okay" else "Could not send. Try again.")
        }
    }

    /** The Help button: the same alert as Help on her screen. */
    fun help() {
        if (_uiState.value.alert) return
        cancelTalk()
        startAlert("Calling your family…")
        alertJob = viewModelScope.launch {
            val sent = withContext(Dispatchers.IO) { allyHttp.postEvent("help", emptyMap()) }
            if (!sent) {
                endAlert("Could not send. Call 112.")
                return@launch
            }
            stayWithHer()
        }
    }

    /** A detected fall, or the hidden test (long press on the title). */
    fun onFall() {
        if (_uiState.value.alert) return
        cancelTalk()
        CareService.showFall(getApplication<Application>()) // screen on, app forward
        getup.onFall()
        startAlert("Are you okay?")
        alertJob = viewModelScope.launch { fallConversation() }
    }

    /** Speak the question, record her answer, speak the reply (the backend runs the Get-Up Vote). */
    private suspend fun fallConversation() {
        val fall = withContext(Dispatchers.IO) { allyHttp.deviceFall() }
        if (fall == null) {
            _uiState.update { it.copy(status = "No connection. Call 112.") }
            return
        }
        Log.i(TAG, "Fall question received, has audio: ${!fall.isNull("audio_base64")}")
        speak(fall)
        var tier: String? = null
        for (attempt in 0 until 2) {
            val wav = listen(ANSWER_MS) ?: break
            Log.i(TAG, "Sending her answer, ${wav.length * 3 / 4 / 1000} kB")
            val reply = withContext(Dispatchers.IO) { allyHttp.deviceAnswer(wav) } ?: break
            Log.i(TAG, "Reply received, empty: ${reply.optBoolean("stt_empty")}")
            speak(reply)
            if (!reply.optBoolean("stt_empty")) {
                tier = reply.str("fall_tier")
                break
            }
        }
        // Yellow, red, or no answer yet: stay with her and speak whatever the backend has for her.
        if (tier == "HARA" || tier == "GREY") endAlert("") else stayWithHer()
    }

    private suspend fun stayWithHer() {
        val until = System.currentTimeMillis() + STAY_MAX_MS
        while (System.currentTimeMillis() < until) {
            delay(PENDING_POLL_MS)
            val msgs = withContext(Dispatchers.IO) { allyHttp.devicePending() } ?: continue
            for (i in 0 until msgs.length()) {
                val m = msgs.getJSONObject(i)
                speak(m)
                if (m.str("kind") == "all_clear") {
                    endAlert("")
                    return
                }
            }
        }
        endAlert("")
    }

    private fun startAlert(status: String) {
        fallDetector.disarm()
        _uiState.update { it.copy(alert = true, status = status, said = "") }
    }

    private fun endAlert(status: String) {
        fallDetector.rearm()
        _uiState.update { it.copy(alert = false, status = status, said = "", recording = false) }
    }

    private suspend fun speak(o: JSONObject) {
        o.str("say")?.let { text -> _uiState.update { it.copy(said = text) } }
        val audioB64 = o.str("audio_base64") ?: return
        try {
            audio.playBase64(audioB64, "mp3")
        } catch (e: Exception) {
            Log.w(TAG, "Playback failed; text is on screen", e)
        }
    }

    /** Record her answer. Needs the app in the foreground (Android 14 mic rule); see bible v5 §17a step 7. */
    private suspend fun listen(ms: Long): String? {
        if (!audio.startRecording()) {
            Log.w(TAG, "Microphone did not start")
            return null
        }
        _uiState.update { it.copy(recording = true, status = "Listening…") }
        delay(ms)
        return stopListening().also { _uiState.update { it.copy(status = "Checking on you…") } }
    }

    private suspend fun stopListening(): String? {
        if (!_uiState.value.recording) return null
        val wav = withContext(Dispatchers.IO) { audio.stopRecordingToWavBase64() }
        _uiState.update { it.copy(recording = false) }
        return wav
    }

    private fun JSONObject.str(key: String): String? = if (isNull(key)) null else optString(key).ifEmpty { null }

    private companion object {
        const val TAG = "RakshakVM"
        const val ANSWER_MS = 6_000L
        const val TALK_MS = 9_000L
        const val SHOW_REPLY_MS = 12_000L
        const val PENDING_POLL_MS = 10_000L
        const val STAY_MAX_MS = 30 * 60_000L
        const val CHECK_MS = 30_000L
        const val RETRY_MS = 5_000L
    }
}
