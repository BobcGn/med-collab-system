package com.example.research

import java.nio.ByteBuffer
import java.nio.file.Files
import java.nio.file.LinkOption
import java.nio.file.Path
import java.nio.file.StandardOpenOption
import java.nio.file.attribute.PosixFilePermissions
import java.security.MessageDigest
import java.util.UUID

internal fun canonicalResearchId(value: String): String {
    if (!value.matches(Regex("[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"))) invalidRequest()
    return value
}
internal fun researchSha256(bytes: ByteArray): String = MessageDigest.getInstance("SHA-256")
    .digest(bytes).joinToString("") { "%02x".format(it.toInt() and 255) }

internal class ResearchArtifactService(directory: Path) {
    private val root = directory.toAbsolutePath().normalize()
    private val marker = root.resolve(".private-research-artifacts-v1")
    init {
        require(root.parent != null)
        checkAncestors()
        if (Files.exists(root) && !Files.exists(marker)) {
            Files.list(root).use { require(!it.findAny().isPresent) { "Research storage must be a dedicated directory" } }
        }
        Files.createDirectories(root)
        permissions(root, "rwx------")
        if (!Files.exists(marker)) Files.writeString(marker, "private-research-artifacts-v1\n", StandardOpenOption.CREATE_NEW)
        checkRoot()
        registerPrivateResearchRoot(root)
    }
    private fun checkAncestors() {
        var path = root.root
        for (part in root) {
            path = path.resolve(part)
            if (Files.isSymbolicLink(path)) integrityFailure()
        }
    }
    private fun checkRoot() {
        checkAncestors()
        if (!Files.isDirectory(root, LinkOption.NOFOLLOW_LINKS) || root.toRealPath() != root ||
            Files.isSymbolicLink(marker) || !Files.isRegularFile(marker, LinkOption.NOFOLLOW_LINKS) ||
            Files.readString(marker) != "private-research-artifacts-v1\n") integrityFailure()
    }
    private fun permissions(path: Path, mode: String) {
        if (Files.getFileStore(path).supportsFileAttributeView("posix"))
            Files.setPosixFilePermissions(path, PosixFilePermissions.fromString(mode))
    }
    fun write(bytes: ByteArray, kind: String, mime: String, rasterSha256: String? = null): ResearchArtifact {
        checkRoot()
        require(kind in setOf("original", "mask", "overlay"))
        if (bytes.size > 80 * 1024 * 1024) contractFailure()
        val id = UUID.randomUUID().toString()
        val path = root.resolve("$id.bin")
        var created = false
        try {
            Files.newByteChannel(path, setOf(StandardOpenOption.CREATE_NEW, StandardOpenOption.WRITE, LinkOption.NOFOLLOW_LINKS)).use {
                created = true
                permissions(path, "rw-------")
                val buffer = ByteBuffer.wrap(bytes)
                while (buffer.hasRemaining()) it.write(buffer)
            }
        } catch (failure: Exception) {
            if (created) Files.deleteIfExists(path)
            throw failure
        }
        return ResearchArtifact(id, kind, mime, researchSha256(bytes), bytes.size.toLong(), rasterSha256)
    }
    fun read(artifact: ResearchArtifact): ByteArray {
        checkRoot()
        val path = root.resolve("${canonicalResearchId(artifact.id)}.bin")
        if (!Files.isRegularFile(path, LinkOption.NOFOLLOW_LINKS) || Files.isSymbolicLink(path) ||
            artifact.bytes !in 0..(80L * 1024 * 1024) || Files.size(path) != artifact.bytes) integrityFailure()
        val bytes = try {
            Files.newByteChannel(path, setOf(StandardOpenOption.READ, LinkOption.NOFOLLOW_LINKS)).use { channel ->
                val buffer = ByteBuffer.allocate(artifact.bytes.toInt())
                while (buffer.hasRemaining()) if (channel.read(buffer) < 0) integrityFailure()
                buffer.array()
            }
        } catch (_: Exception) { integrityFailure() }
        if (researchSha256(bytes) != artifact.sha256) integrityFailure()
        return bytes
    }
    fun delete(artifact: ResearchArtifact) {
        read(artifact)
        Files.delete(root.resolve("${canonicalResearchId(artifact.id)}.bin"))
    }
}
