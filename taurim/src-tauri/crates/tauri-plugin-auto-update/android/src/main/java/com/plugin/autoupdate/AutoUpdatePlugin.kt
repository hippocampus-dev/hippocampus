package com.plugin.autoupdate

import android.app.Activity
import android.app.ActivityManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageInstaller
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import android.util.Log
import androidx.core.content.ContextCompat
import androidx.core.content.IntentCompat
import app.tauri.annotation.Command
import app.tauri.annotation.InvokeArg
import app.tauri.annotation.TauriPlugin
import app.tauri.plugin.Invoke
import app.tauri.plugin.JSObject
import app.tauri.plugin.Plugin
import java.io.File
import java.math.BigInteger
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.Signature
import java.security.interfaces.ECPublicKey
import java.security.spec.ECGenParameterSpec
import java.util.concurrent.atomic.AtomicReference
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

@InvokeArg
class AuthorizeArgs {
    var url: String = ""
}

@InvokeArg
class DpopPublicKeyArgs {
    var rotate: Boolean = false
}

@InvokeArg
class DpopSignArgs {
    var input: String = ""
}

@InvokeArg
class InstallUpdateArgs {
    var path: String = ""
}

@TauriPlugin
class AutoUpdatePlugin(private val activity: Activity) : Plugin(activity) {
    private val supervisorJob = SupervisorJob()
    private val scope = CoroutineScope(Dispatchers.IO + supervisorJob)
    private val handler = Handler(Looper.getMainLooper())

    private var pendingAuthorization: Invoke? = null

    private val pendingInstall = AtomicReference<Invoke?>(null)

    private var receiverRegistered: Boolean = false

    private val installReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            when (val status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
                PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                    Log.d("AutoUpdatePlugin", "Install needs user action")
                    IntentCompat.getParcelableExtra(intent, Intent.EXTRA_INTENT, Intent::class.java)?.let {
                        activity.startActivity(it)
                    }
                }
                PackageInstaller.STATUS_SUCCESS -> {
                    Log.d("AutoUpdatePlugin", "Update installed")
                    pendingInstall.getAndSet(null)?.resolve()
                }
                else -> {
                    val message = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE)
                        ?: "Install failed with status $status"
                    Log.e("AutoUpdatePlugin", "Install failed: status=$status message=$message")
                    pendingInstall.getAndSet(null)?.reject(message)
                }
            }
        }
    }

    override fun load(webView: android.webkit.WebView) {
        super.load(webView)

        ContextCompat.registerReceiver(
            activity,
            installReceiver,
            IntentFilter(ACTION_INSTALL_STATUS),
            ContextCompat.RECEIVER_NOT_EXPORTED
        )
        receiverRegistered = true
    }

    override fun onDestroy() {
        if (receiverRegistered) {
            activity.unregisterReceiver(installReceiver)
        }
        handler.removeCallbacksAndMessages(null)
        supervisorJob.cancel()
        super.onDestroy()
    }

    override fun onNewIntent(intent: Intent) {
        val data = intent.data ?: return
        if (intent.action != Intent.ACTION_VIEW || data.host != CALLBACK_HOST || data.path != CALLBACK_PATH) {
            return
        }
        val invoke = pendingAuthorization ?: return
        pendingAuthorization = null
        handler.removeCallbacksAndMessages(null)
        Log.d("AutoUpdatePlugin", "Received sign-in callback")
        val result = JSObject()
        data.queryParameterNames.forEach { result.put(it, data.getQueryParameter(it)) }
        invoke.resolve(result)
    }

    @Command
    fun authorize(invoke: Invoke) {
        val url = invoke.parseArgs(AuthorizeArgs::class.java).url
        pendingAuthorization = invoke
        handler.postDelayed({
            pendingAuthorization?.reject("No sign-in callback within ${AUTHORIZE_TIMEOUT_MILLISECONDS}ms")
            pendingAuthorization = null
        }, AUTHORIZE_TIMEOUT_MILLISECONDS)
        activity.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
    }

    private fun dpopKeyStore(): KeyStore {
        val keyStore = KeyStore.getInstance(ANDROID_KEY_STORE).apply { load(null) }
        if (!keyStore.containsAlias(DPOP_KEY_ALIAS)) {
            KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, ANDROID_KEY_STORE).apply {
                initialize(
                    KeyGenParameterSpec.Builder(DPOP_KEY_ALIAS, KeyProperties.PURPOSE_SIGN)
                        .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
                        .setDigests(KeyProperties.DIGEST_SHA256)
                        .build()
                )
            }.generateKeyPair()
        }
        return keyStore
    }

    // https://www.rfc-editor.org/rfc/rfc7518#section-6.2.1.2 and https://www.rfc-editor.org/rfc/rfc7518#section-3.4 take fixed 32-byte big-endian integers
    private fun fixed(value: BigInteger): ByteArray = value.toByteArray().takeLast(32).toByteArray().let { ByteArray(32 - it.size) + it }

    private fun base64url(bytes: ByteArray): String = Base64.encodeToString(bytes, Base64.URL_SAFE or Base64.NO_PADDING or Base64.NO_WRAP)

    @Command
    fun dpopPublicKey(invoke: Invoke) {
        if (invoke.parseArgs(DpopPublicKeyArgs::class.java).rotate) {
            KeyStore.getInstance(ANDROID_KEY_STORE).apply { load(null) }.deleteEntry(DPOP_KEY_ALIAS)
        }
        val point = (dpopKeyStore().getCertificate(DPOP_KEY_ALIAS).publicKey as ECPublicKey).w
        val result = JSObject()
        result.put("x", base64url(fixed(point.affineX)))
        result.put("y", base64url(fixed(point.affineY)))
        invoke.resolve(result)
    }

    @Command
    fun dpopSign(invoke: Invoke) {
        val input = invoke.parseArgs(DpopSignArgs::class.java).input
        val der = Signature.getInstance("SHA256withECDSA").run {
            initSign(dpopKeyStore().getKey(DPOP_KEY_ALIAS, null) as PrivateKey)
            update(input.toByteArray(Charsets.US_ASCII))
            sign()
        }
        // SEQUENCE { INTEGER r, INTEGER s } with a one-byte length, as a P-256 signature is at most 72 bytes
        val rLength = der[3].toInt()
        val r = BigInteger(1, der.copyOfRange(4, 4 + rLength))
        val s = BigInteger(1, der.copyOfRange(6 + rLength, der.size))
        val result = JSObject()
        result.put("signature", base64url(fixed(r) + fixed(s)))
        invoke.resolve(result)
    }

    @Command
    fun installUpdate(invoke: Invoke) {
        val apk = File(invoke.parseArgs(InstallUpdateArgs::class.java).path)

        @Suppress("DEPRECATION")
        val timerRunning = activity.getSystemService(ActivityManager::class.java)
            .getRunningServices(Int.MAX_VALUE)
            .any { it.service.className == TIMER_SERVICE_CLASS_NAME }
        if (timerRunning) {
            invoke.reject("A timer is running")
            return
        }
        if (!activity.packageManager.canRequestPackageInstalls()) {
            activity.startActivity(
                Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${activity.packageName}"))
            )
            invoke.reject("Installing unknown apps is not allowed for ${activity.packageName}")
            return
        }
        pendingInstall.set(invoke)

        scope.launch {
            val installer = activity.packageManager.packageInstaller
            var sessionId: Int? = null
            try {
                val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
                    setAppPackageName(activity.packageName)
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                        setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
                    }
                }
                sessionId = installer.createSession(params)
                installer.openSession(sessionId).use { session ->
                    session.openWrite(apk.name, 0, apk.length()).use { output ->
                        apk.inputStream().use { it.copyTo(output) }
                        session.fsync(output)
                    }
                    val intent = Intent(ACTION_INSTALL_STATUS).setPackage(activity.packageName)
                    val pendingIntent = PendingIntent.getBroadcast(
                        activity,
                        sessionId,
                        intent,
                        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_MUTABLE
                    )
                    Log.d("AutoUpdatePlugin", "Committing install session $sessionId")
                    session.commit(pendingIntent.intentSender)
                }
            } catch (e: Exception) {
                Log.e("AutoUpdatePlugin", "Failed to install update", e)
                sessionId?.let { installer.abandonSession(it) }
                pendingInstall.getAndSet(null)?.reject(e.message ?: "Failed to install update")
            }
        }
    }

    companion object {
        const val ACTION_INSTALL_STATUS = "com.plugin.autoupdate.INSTALL_STATUS"
        const val TIMER_SERVICE_CLASS_NAME = "com.plugin.timer.TimerService"
        const val CALLBACK_HOST = "tauri-releases-public.kaidotio.dev"
        const val CALLBACK_PATH = "/taurim/callback"
        const val AUTHORIZE_TIMEOUT_MILLISECONDS = 600_000L
        const val ANDROID_KEY_STORE = "AndroidKeyStore"
        const val DPOP_KEY_ALIAS = "dpop"
    }
}
