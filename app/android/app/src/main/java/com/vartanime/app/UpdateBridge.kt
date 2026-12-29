package com.vartanime.app

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import java.io.File

// Dipanggil dari Python (Chaquopy, vartanime/update.py::_install_android)
// pas update APK selesai didownload + SHA256 cocok. Buka installer sistem
// pakai FileProvider — file APK nggak pernah mampir browser/Downloads.
object UpdateBridge {

  @JvmStatic
  fun installApk(path: String) {
    val activity = MainActivity.instance ?: return
    val apk = File(path)
    if (!apk.exists()) return
    val intent = Intent(Intent.ACTION_VIEW).apply {
      val uri = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
        FileProvider.getUriForFile(activity, "com.vartanime.app.fileprovider", apk)
      } else {
        @Suppress("DEPRECATION") Uri.fromFile(apk)
      }
      setDataAndType(uri, "application/vnd.android.package-archive")
      flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_GRANT_READ_URI_PERMISSION
    }
    activity.startActivity(intent)
  }

  // Android 8+: install dari sumber tak dikenal harus diizinkan per-app.
  // Jalanin dari UI pas user nutup prompt update tanpa install (best-effort).
  @JvmStatic
  fun canInstallUnknownSources(): Boolean {
    val activity = MainActivity.instance ?: return false
    return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
      activity.packageManager.canRequestPackageInstalls()
    } else true
  }

  @JvmStatic
  fun openUnknownSourcesSettings() {
    val activity = MainActivity.instance ?: return
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
      val intent = Intent(
        Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
        Uri.parse("package:" + activity.packageName)
      )
      activity.startActivity(intent)
    }
  }
}
