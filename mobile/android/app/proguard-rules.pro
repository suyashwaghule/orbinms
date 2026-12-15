# OrbiNMS Android R8 / ProGuard keep rules for Capacitor 7 & native plugins

-keepattributes *Annotation*,SourceFile,LineNumberTable
-renamesourcefileattribute SourceFile

# Capacitor core bridge, plugin annotations, and WebView JS interfaces
-keep class com.getcapacitor.** { *; }
-keep class com.capacitorjs.plugins.** { *; }
-keep class online.shyamsundarwaghule.orbinms.** { *; }
-keepclassmembers class * {
    @android.webkit.JavascriptInterface <methods>;
}
-keepclassmembers class * {
    @com.getcapacitor.PluginMethod <methods>;
}

# Native Biometric (Keystore / BiometricPrompt)
-keep class ee.forgr.biometric.** { *; }
-keep class androidx.biometric.** { *; }

# ML Kit Barcode Scanning & Play Services
-keep class io.capawesome.capacitorjs.plugins.mlkit.barcodescanning.** { *; }
-keep class com.google.mlkit.** { *; }
-dontwarn com.google.mlkit.**
-keep class com.google.android.gms.location.** { *; }
-keep class com.google.firebase.** { *; }
-dontwarn com.google.firebase.**
-dontwarn com.google.android.gms.**

