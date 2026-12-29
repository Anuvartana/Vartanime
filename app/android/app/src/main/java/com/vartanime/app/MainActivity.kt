package com.vartanime.app

import android.os.Build
import android.os.Bundle

import com.facebook.react.ReactActivity
import com.facebook.react.ReactActivityDelegate
import com.facebook.react.defaults.DefaultNewArchitectureEntryPoint.fabricEnabled
import com.facebook.react.defaults.DefaultReactActivityDelegate

import expo.modules.ReactActivityDelegateWrapper

// Android: backend tertanam (Chaquopy) di dalam proses ini → localhost langsung.
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform

class MainActivity : ReactActivity() {
  companion object {
    @Volatile var instance: MainActivity? = null
      private set
  }

  override fun onCreate(savedInstanceState: Bundle?) {
    instance = this
    // Set the theme to AppTheme BEFORE onCreate to support
    // coloring the background, status bar, and navigation bar.
    // This is required for expo-splash-screen.
    setTheme(R.style.AppTheme);
    startPythonBackend();
    super.onCreate(null)
  }

  override fun onDestroy() {
    if (instance === this) instance = null
    super.onDestroy()
  }

  // Start the embedded Python backend (127.0.0.1:8756) in this process.
  private fun startPythonBackend() {
    try {
      if (!Python.isStarted()) {
        Python.start(AndroidPlatform(this))
      }
      // Versi jalan buat updater: BuildConfig.VERSION_NAME (build.gradle
      // versionName) — sumber yang sama yang dipake installer Android.
      System.setProperty("vartanime.version", BuildConfig.VERSION_NAME)
      Python.getInstance().getModule("backend_launcher")
        .callAttr("start", filesDir.absolutePath)
    } catch (e: Exception) {
      e.printStackTrace()
    }
  }

  /**
   * Returns the name of the main component registered from JavaScript. This is used to schedule
   * rendering of the component.
   */
  override fun getMainComponentName(): String = "main"

  /**
   * Returns the instance of the [ReactActivityDelegate]. We use [DefaultReactActivityDelegate]
   * which allows you to enable New Architecture with a single boolean flags [fabricEnabled]
   */
  override fun createReactActivityDelegate(): ReactActivityDelegate {
    return ReactActivityDelegateWrapper(
          this,
          BuildConfig.IS_NEW_ARCHITECTURE_ENABLED,
          object : DefaultReactActivityDelegate(
              this,
              mainComponentName,
              fabricEnabled
          ){})
  }

  /**
    * Align the back button behavior with Android S
    * where moving root activities to background instead of finishing activities.
    * @see <a href="https://developer.android.com/reference/android/app/Activity#onBackPressed()">onBackPressed</a>
    */
  override fun invokeDefaultOnBackPressed() {
      if (Build.VERSION.SDK_INT <= Build.VERSION_CODES.R) {
          if (!moveTaskToBack(false)) {
              // For non-root activities, use the default implementation to finish them.
              super.invokeDefaultOnBackPressed()
          }
          return
      }

      // Use the default back button implementation on Android S
      // because it's doing more than [Activity.moveTaskToBack] in fact.
      super.invokeDefaultOnBackPressed()
  }
}
