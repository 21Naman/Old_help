package com.rakshak.wear.health

import android.content.Context
import android.hardware.Sensor
import android.hardware.SensorEvent
import android.hardware.SensorEventListener
import android.hardware.SensorManager
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeoutOrNull
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.coroutines.resume

/**
 * Spot heart rate from [Sensor.TYPE_HEART_RATE] (median of up to five readings). The plain sensor
 * API is used so the app also runs on Wear OS 2, which has no Health Services. Needs BODY_SENSORS.
 */
class HeartRateReader(context: Context) {
    private val sensorManager = context.getSystemService(Context.SENSOR_SERVICE) as SensorManager

    suspend fun measureBpm(timeoutMs: Long = 12_000L): Double? {
        val sensor = sensorManager.getDefaultSensor(Sensor.TYPE_HEART_RATE) ?: return null
        val samples = CopyOnWriteArrayList<Double>()
        withTimeoutOrNull(timeoutMs) {
            suspendCancellableCoroutine { cont ->
                val done = AtomicBoolean(false)
                val listener = object : SensorEventListener {
                    override fun onSensorChanged(event: SensorEvent?) {
                        val bpm = event?.values?.firstOrNull()?.toDouble() ?: return
                        if (bpm in 35.0..220.0) samples += bpm
                        if (samples.size >= 5 && done.compareAndSet(false, true)) {
                            sensorManager.unregisterListener(this)
                            cont.resume(Unit)
                        }
                    }

                    override fun onAccuracyChanged(sensor: Sensor?, accuracy: Int) = Unit
                }
                sensorManager.registerListener(listener, sensor, SensorManager.SENSOR_DELAY_NORMAL)
                cont.invokeOnCancellation { sensorManager.unregisterListener(listener) }
            }
        }
        val sorted = samples.sorted()
        if (sorted.isEmpty()) return null
        val mid = sorted.size / 2
        return if (sorted.size % 2 == 0) (sorted[mid - 1] + sorted[mid]) / 2.0 else sorted[mid]
    }
}
