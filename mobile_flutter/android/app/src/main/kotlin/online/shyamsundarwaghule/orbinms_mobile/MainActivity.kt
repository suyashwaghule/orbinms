package online.shyamsundarwaghule.orbinms_mobile

import android.os.Build
import android.os.Bundle
import android.view.WindowManager
import io.flutter.embedding.android.FlutterFragmentActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

/**
 * Uses FlutterFragmentActivity so Android BiometricPrompt (local_auth) works reliably.
 * Dismisses the Android 12+ system starting window immediately with zero splash exit animation.
 * Exposes a minimal security channel to toggle WindowManager.LayoutParams.FLAG_SECURE.
 */
class MainActivity : FlutterFragmentActivity() {
    companion object {
        private const val SECURITY_CHANNEL = "orbinms/security"
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            splashScreen.setOnExitAnimationListener { splashScreenView ->
                splashScreenView.remove()
            }
        }
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(
            flutterEngine.dartExecutor.binaryMessenger,
            SECURITY_CHANNEL,
        ).setMethodCallHandler { call, result ->
            when (call.method) {
                "setFlagSecure" -> {
                    val enabled = call.argument<Boolean>("enabled") ?: false
                    runOnUiThread {
                        if (enabled) {
                            window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
                        } else {
                            window.clearFlags(WindowManager.LayoutParams.FLAG_SECURE)
                        }
                    }
                    result.success(enabled)
                }
                "getFlagSecure" -> {
                    val flags = window.attributes.flags
                    val enabled = (flags and WindowManager.LayoutParams.FLAG_SECURE) != 0
                    result.success(enabled)
                }
                else -> result.notImplemented()
            }
        }
    }
}
