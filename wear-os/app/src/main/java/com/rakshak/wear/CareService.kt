package com.rakshak.wear

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import android.os.PowerManager

/**
 * Keeps the app's process, sensors and microphone usable while it is not on screen.
 * Android 14 only allows a background microphone from a foreground service that was started while
 * the app was visible, so [MainActivity] starts this as soon as permissions are granted.
 */
class CareService : Service() {

    private var wakeLock: PowerManager.WakeLock? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        createChannels(this)
        val notification = Notification.Builder(this, CHANNEL_QUIET)
            .setContentTitle(getString(R.string.app_name))
            .setContentText("Watching out for a fall")
            .setSmallIcon(android.R.drawable.ic_dialog_alert)
            .setContentIntent(openApp(this))
            .setOngoing(true)
            .build()

        var types = 0
        if (granted(Manifest.permission.RECORD_AUDIO)) types = types or ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE
        if (Build.VERSION.SDK_INT >= 34 &&
            (granted(Manifest.permission.ACTIVITY_RECOGNITION) || granted(Manifest.permission.BODY_SENSORS))
        ) {
            types = types or ServiceInfo.FOREGROUND_SERVICE_TYPE_HEALTH
        }
        if (types == 0) {
            stopSelf()
            return START_NOT_STICKY
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(NOTIFICATION_ID, notification, types)
        } else {
            startForeground(NOTIFICATION_ID, notification) // Wear OS 2 has no service types
        }

        if (wakeLock == null) {
            wakeLock = (getSystemService(Context.POWER_SERVICE) as PowerManager)
                .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "suraksha:care")
                .apply { acquire(WAKE_MS) } // one demo day; battery is not a concern here
        }
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        wakeLock?.takeIf { it.isHeld }?.release()
        wakeLock = null
        super.onDestroy()
    }

    private fun granted(permission: String) = checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED

    companion object {
        private const val CHANNEL_QUIET = "care"
        private const val CHANNEL_FALL = "fall"
        private const val NOTIFICATION_ID = 1
        private const val FALL_NOTIFICATION_ID = 2
        private const val WAKE_MS = 24L * 60 * 60 * 1000

        fun start(context: Context) {
            context.startForegroundService(Intent(context, CareService::class.java))
        }

        fun stop(context: Context) {
            context.stopService(Intent(context, CareService::class.java))
        }

        /** Light the screen and bring the app forward when a fall fires while it is hidden. */
        fun showFall(context: Context) {
            createChannels(context)
            val open = openApp(context)
            val notification = Notification.Builder(context, CHANNEL_FALL)
                .setContentTitle("Suraksha")
                .setContentText("Are you okay?")
                .setSmallIcon(android.R.drawable.ic_dialog_alert)
                .setCategory(Notification.CATEGORY_ALARM)
                .setContentIntent(open)
                .setFullScreenIntent(open, true)
                .setAutoCancel(true)
                .build()
            context.getSystemService(NotificationManager::class.java).notify(FALL_NOTIFICATION_ID, notification)
        }

        private fun openApp(context: Context): PendingIntent = PendingIntent.getActivity(
            context,
            0,
            Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )

        private fun createChannels(context: Context) {
            val manager = context.getSystemService(NotificationManager::class.java)
            manager.createNotificationChannel(NotificationChannel(CHANNEL_QUIET, "Watching", NotificationManager.IMPORTANCE_LOW))
            manager.createNotificationChannel(NotificationChannel(CHANNEL_FALL, "Fall check", NotificationManager.IMPORTANCE_HIGH))
        }
    }
}
