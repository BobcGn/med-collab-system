package com.example.research

import com.example.database.repository.ResearchRepository
import database.table.ResearchArtifacts
import database.table.ResearchAssociationEvents
import database.table.ResearchResults
import kotlinx.coroutines.runBlocking
import org.jetbrains.exposed.sql.Database
import org.jetbrains.exposed.sql.SchemaUtils
import org.jetbrains.exposed.sql.transactions.transaction
import java.awt.image.BufferedImage
import java.io.ByteArrayOutputStream
import java.nio.file.Files
import java.time.Instant
import java.util.Base64
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import javax.imageio.ImageIO
import kotlin.test.*

class ResearchLifecycleTest {
    @Test fun failedInitialInsertCompensatesTheNewOriginalBlob() = runBlocking {
        Database.connect("jdbc:h2:mem:${UUID.randomUUID()};MODE=MySQL;DB_CLOSE_DELAY=-1",driver="org.h2.Driver")
        val root = Files.createTempDirectory("research-insert-rollback-").toRealPath()
        try {
            val bytes = ByteArrayOutputStream().use { out -> ImageIO.write(BufferedImage(8,8,BufferedImage.TYPE_INT_RGB),"png",out); out.toByteArray() }
            val service = ResearchSegmentationService(ResearchSettings(),ResearchRepository(),ResearchArtifactService(root))
            assertFailsWith<Exception> {
                service.segment(ResearchIdentity(UUID.randomUUID().toString(),"H1"),"data:image/png;base64,"+Base64.getEncoder().encodeToString(bytes))
            }
            Files.list(root).use { assertEquals(0L,it.filter { p -> p.fileName.toString().endsWith(".bin") }.count()) }
        } finally { root.toFile().deleteRecursively() }
    }
    @Test fun deletionHoldsTheOwnedRowLockAcrossItsFreshArtifactSnapshotAndCleanup() {
        Database.connect("jdbc:h2:mem:${UUID.randomUUID()};MODE=MySQL;DB_CLOSE_DELAY=-1",driver="org.h2.Driver")
        transaction { SchemaUtils.create(ResearchResults,ResearchArtifacts,ResearchAssociationEvents) }
        val root = Files.createTempDirectory("research-delete-completion-race-").toRealPath()
        val pool = Executors.newFixedThreadPool(2)
        val snapshotTaken = CountDownLatch(1); val allowDelete = CountDownLatch(1)
        val completionEntered = CountDownLatch(1); val completionFinished = CountDownLatch(1)
        try {
            val storage = ResearchArtifactService(root); val repository = ResearchRepository()
            val owner = ResearchIdentity(UUID.randomUUID().toString(),"H1")
            val original = storage.write(byteArrayOf(1),"original","image/png")
            val extra = storage.write(byteArrayOf(2),"mask","image/png")
            val now = Instant.now().toString()
            val pending = ResearchResult(UUID.randomUUID().toString(),"pending",now,now,1,1,original.sha256,listOf(original))
            repository.create(owner,pending)
            val deleting = pool.submit {
                repository.delete(owner,pending.id) { current ->
                    assertEquals(listOf(original),current)
                    snapshotTaken.countDown()
                    assertTrue(allowDelete.await(5,TimeUnit.SECONDS))
                    current.forEach { storage.delete(it) }
                }
            }
            assertTrue(snapshotTaken.await(5,TimeUnit.SECONDS))
            val completing = pool.submit<Int> {
                completionEntered.countDown()
                try {
                    repository.complete(owner,pending.copy(status="failed",artifacts=listOf(original,extra)),listOf(extra))
                    200
                } catch (failure: ResearchFailure) { failure.status }
                finally { completionFinished.countDown() }
            }
            assertTrue(completionEntered.await(5,TimeUnit.SECONDS))
            assertFalse(completionFinished.await(150,TimeUnit.MILLISECONDS),"Completion must wait for deletion's owned row lock")
            allowDelete.countDown(); deleting.get(5,TimeUnit.SECONDS)
            assertEquals(404,completing.get(5,TimeUnit.SECONDS))
            assertEquals(404,assertFailsWith<ResearchFailure> { repository.get(owner,pending.id) }.status)
            storage.delete(extra)
        } finally { allowDelete.countDown(); pool.shutdownNow(); root.toFile().deleteRecursively() }
    }
    @Test fun deletionAfterCompletionRemovesItsCurrentMaskAndOverlayToo() {
        Database.connect("jdbc:h2:mem:${UUID.randomUUID()};MODE=MySQL;DB_CLOSE_DELAY=-1",driver="org.h2.Driver")
        transaction { SchemaUtils.create(ResearchResults,ResearchArtifacts,ResearchAssociationEvents) }
        val root = Files.createTempDirectory("research-complete-before-delete-").toRealPath()
        try {
            val storage = ResearchArtifactService(root); val repository = ResearchRepository()
            val owner = ResearchIdentity(UUID.randomUUID().toString(),"H1")
            val original = storage.write(byteArrayOf(1),"original","image/png")
            val added = listOf(storage.write(byteArrayOf(2),"mask","image/png"),storage.write(byteArrayOf(3),"overlay","image/png"))
            val now = Instant.now().toString()
            val pending = ResearchResult(UUID.randomUUID().toString(),"pending",now,now,1,1,original.sha256,listOf(original))
            repository.create(owner,pending)
            repository.complete(owner,pending.copy(status="failed",artifacts=listOf(original)+added),added)
            ResearchSegmentationService(ResearchSettings(),repository,storage).delete(owner,pending.id)
            Files.list(root).use { assertEquals(0L,it.filter { p -> p.fileName.toString().endsWith(".bin") }.count()) }
            assertTrue(repository.list(owner).isEmpty())
        } finally { root.toFile().deleteRecursively() }
    }
}
