package com.pipo.kidtv.data

import java.security.MessageDigest
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.PBEKeySpec

/**
 * Verifies Python backend PBKDF2 hashes offline:
 * format = "pbkdf2_sha256$<iterations>$<salt_utf8>$<hex_digest>"
 */
object PinVerifier {
    fun verifyPbkdf2Sha256(plain: String, storedHash: String): Boolean {
        if (plain.isEmpty() || storedHash.isEmpty()) return false
        val parts = storedHash.split("$")
        if (parts.size != 4 || parts[0] != "pbkdf2_sha256") return false
        val iterations = parts[1].toIntOrNull() ?: return false
        val salt = parts[2].toByteArray(Charsets.UTF_8)
        val expectedBytes = hexToBytes(parts[3]) ?: return false

        val spec = PBEKeySpec(plain.toCharArray(), salt, iterations, expectedBytes.size * 8)
        val factory = SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256")
        val derived = factory.generateSecret(spec).encoded
        return MessageDigest.isEqual(derived, expectedBytes)
    }

    private fun hexToBytes(hex: String): ByteArray? {
        if (hex.length % 2 != 0) return null
        return try {
            ByteArray(hex.length / 2) { idx ->
                hex.substring(idx * 2, idx * 2 + 2).toInt(16).toByte()
            }
        } catch (_: NumberFormatException) {
            null
        }
    }
}

object PinEntryRules {
    const val MAX_LENGTH = 6

    /** Digits after which the keypad submits by itself, or null when an OK key is needed. */
    fun autoSubmitLength(childPin: String?, parentPinLength: Int, parentAttemptFailed: Boolean): Int? = when {
        childPin != null -> childPin.length.coerceIn(1, MAX_LENGTH)
        // After a wrong attempt stop trusting the cached length: the PIN may have been changed
        parentAttemptFailed || parentPinLength !in 4..MAX_LENGTH -> null
        else -> parentPinLength
    }

    fun autoSubmitLengthByCount(expectedLen: Int, attemptFailed: Boolean): Int? =
        if (attemptFailed || expectedLen !in 4..MAX_LENGTH) null else expectedLen
}
