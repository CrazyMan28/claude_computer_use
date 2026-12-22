package dev.ccu.phone.bg

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import dev.ccu.phone.R
import dev.ccu.phone.core.Kind
import dev.ccu.phone.core.Names
import dev.ccu.phone.core.RequestTracker
import dev.ccu.phone.core.Waiting
import dev.ccu.phone.ui.ApprovalActivity
import dev.ccu.phone.ui.MainActivity
import dev.ccu.phone.ui.StopActivity

/** Notifications name who asks and what kind of thing it is. Never the message. */
class Notices(private val context: Context) {
    private val manager = context.getSystemService(NotificationManager::class.java)

    init {
        manager.createNotificationChannels(listOf(
            NotificationChannel(REQUESTS, "Requests", NotificationManager.IMPORTANCE_HIGH).apply {
                description = "An agent is waiting for your answer"
                lockscreenVisibility = Notification.VISIBILITY_PRIVATE
            },
            NotificationChannel(CONNECTION, "Connection", NotificationManager.IMPORTANCE_LOW).apply {
                description = "Shows that ccu is listening for requests"
                setShowBadge(false)
            }))
    }

    fun allowed(): Boolean = manager.areNotificationsEnabled() && (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
        context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED)

    fun show(diff: RequestTracker.Diff) {
        diff.gone.forEach(::clear)
        diff.fresh.forEach(::show)
    }

    fun clear(id: String) = manager.cancel(id, REQUEST_ID)

    fun clearRequests() = manager.activeNotifications.filter { it.id == REQUEST_ID }.forEach { manager.cancel(it.tag, it.id) }

    private fun show(w: Waiting) {
        val left = (w.expires * 1000).toLong() - System.currentTimeMillis()
        if (left <= 0) return
        val open = activity(Intent(context, ApprovalActivity::class.java).putExtra(ApprovalActivity.ID, w.id), w.id)
        val deny = PendingIntent.getBroadcast(context, 0,
            Intent(context, DenyReceiver::class.java).setAction(w.id), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        fun base(title: String) = NotificationCompat.Builder(context, REQUESTS)
            .setSmallIcon(R.drawable.ic_notice)
            .setColor(FRAME)
            .setContentTitle(title)
            .setCategory(NotificationCompat.CATEGORY_REMINDER)
        manager.notify(w.id, REQUEST_ID, base(Names.request(w.actor, Kind.of(w.kind)))
            .setContentText("Open to read it and answer")
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setPublicVersion(base("A request is waiting").build())
            .setContentIntent(open)
            .setAutoCancel(true)
            .setTimeoutAfter(left)
            .addAction(0, "Read it", open)
            .addAction(0, "Deny", deny)
            .build())
    }

    fun ongoing(computer: String, status: Link.Status): Notification =
        NotificationCompat.Builder(context, CONNECTION)
            .setSmallIcon(R.drawable.ic_notice)
            .setColor(FRAME)
            .setContentTitle(if (status.connected) "Listening to $computer" else "Not connected to $computer")
            .setContentText(when {
                status.connected -> "New requests will ring here"
                else -> status.reason ?: "Connecting"
            })
            .setContentIntent(activity(Intent(context, MainActivity::class.java), "main"))
            .addAction(0, "Stop everything", activity(Intent(context, StopActivity::class.java), "stop"))
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setShowWhen(false)
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setForegroundServiceBehavior(NotificationCompat.FOREGROUND_SERVICE_IMMEDIATE)
            .build()

    fun update(ongoing: Notification) = manager.notify(ONGOING_ID, ongoing)

    /** The action makes each one distinct, so one request's button can't be rewritten to open another. */
    private fun activity(intent: Intent, action: String): PendingIntent = PendingIntent.getActivity(context, 0,
        intent.setAction(action).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)

    companion object {
        const val ONGOING_ID = 1
        private const val REQUEST_ID = 2
        private const val REQUESTS = "requests"
        private const val CONNECTION = "connection"
        private const val FRAME = 0xFF12254A.toInt()
    }
}
