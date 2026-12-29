package com.pipo.kidtv.guard

import android.content.Context
import android.content.Intent
import androidx.core.content.FileProvider
import com.pipo.kidtv.data.AppUpdateInfo
import java.io.File

object OtaUpdater {
    fun shouldOfferUpdate(currentVersionCode: Int, info: AppUpdateInfo): Boolean =
        info.apkAvailable && info.versionCode > currentVersionCode && info.downloadUrl.isNotBlank()

    fun resolveDownloadUrl(serverBaseUrl: String, downloadUrl: String): String {
        val clean = downloadUrl.trim()
        return if (clean.startsWith("http://") || clean.startsWith("https://")) {
            clean
        } else {
            "${serverBaseUrl.trimEnd('/')}/${clean.trimStart('/')}"
        }
    }

    fun launchApkInstaller(context: Context, apkFile: File): Boolean = runCatching {
        val uri = FileProvider.getUriForFile(
            context,
            "${context.packageName}.fileprovider",
            apkFile
        )
        val intent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        context.startActivity(intent)
        true
    }.getOrDefault(false)
}
