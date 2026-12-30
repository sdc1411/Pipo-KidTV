package com.pipo.kidtv

import com.pipo.kidtv.data.QuestionImageLoader
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files

class QuestionImageLoaderTest {
    @Test
    fun tokenOnlyGoesToThePairedServer() {
        val own = "https://kidtv.local"
        assertTrue(QuestionImageLoader.isOwnServer(own, "https://kidtv.local/api/media/a.png"))
        assertFalse(QuestionImageLoader.isOwnServer(own, "https://kidtv.local.evil.com/a.png"))
        assertFalse(QuestionImageLoader.isOwnServer(own, "http://kidtv.local/a.png"))
        assertFalse(QuestionImageLoader.isOwnServer(own, "https://vidu.com/a.png"))
    }

    @Test
    fun diskCachePersistsBytesAndTrimsOldestWhenExceedingLimit() {
        val dir = Files.createTempDirectory("pipo_img_cache_test").toFile()
        try {
            QuestionImageLoader.initForTest(dir, maxBytes = 100L)
            val a = ByteArray(40) { 1 }
            val b = ByteArray(40) { 2 }
            val c = ByteArray(40) { 3 }

            QuestionImageLoader.writeToDisk("https://kidtv.local/api/media/a.png", a)
            File(dir, QuestionImageLoader.cacheKeyFor("https://kidtv.local/api/media/a.png"))
                .setLastModified(1000L)

            QuestionImageLoader.writeToDisk("https://kidtv.local/api/media/b.png", b)
            File(dir, QuestionImageLoader.cacheKeyFor("https://kidtv.local/api/media/b.png"))
                .setLastModified(2000L)

            // Adding c pushes total to 120 > 100 -> oldest (a) should be evicted
            QuestionImageLoader.writeToDisk("https://kidtv.local/api/media/c.png", c)

            assertNull(QuestionImageLoader.readFromDisk("https://kidtv.local/api/media/a.png"))
            val readB = QuestionImageLoader.readFromDisk("https://kidtv.local/api/media/b.png")
            val readC = QuestionImageLoader.readFromDisk("https://kidtv.local/api/media/c.png")
            assertNotNull(readB)
            assertNotNull(readC)
            assertArrayEquals(b, readB)
            assertArrayEquals(c, readC)

            val files = dir.listFiles { f -> f.name.endsWith(".bin") }.orEmpty()
            assertEquals(2, files.size)
            assertTrue(files.sumOf { it.length() } <= 100L)
        } finally {
            dir.deleteRecursively()
        }
    }
}
