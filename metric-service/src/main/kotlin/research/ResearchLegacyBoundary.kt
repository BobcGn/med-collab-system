package com.example.research

import java.nio.file.Files
import java.nio.file.LinkOption
import java.nio.file.Path
import java.util.concurrent.ConcurrentHashMap

private val privateResearchRoots = ConcurrentHashMap.newKeySet<Path>()
internal fun registerPrivateResearchRoot(root: Path) { privateResearchRoots.add(root.toAbsolutePath().normalize()) }

internal fun requireNonResearchLocalFile(path: Path) {
    val normalized = path.toAbsolutePath().normalize()
    val configured = Path.of(System.getenv("METRIC_RESEARCH_STORAGE_DIR") ?: ".data/metric-research").toAbsolutePath().normalize()
    val candidates = listOfNotNull(normalized, runCatching { normalized.toRealPath() }.getOrNull())
    val roots = privateResearchRoots + configured
    if (candidates.any { candidate -> roots.any { candidate.startsWith(it) } }) denied()
    for (candidate in candidates) {
        var ancestor: Path? = candidate.parent
        while (ancestor != null) {
            if (Files.isRegularFile(ancestor.resolve(".private-research-artifacts-v1"), LinkOption.NOFOLLOW_LINKS)) denied()
            ancestor = ancestor.parent
        }
    }
}
private fun denied(): Nothing = throw IllegalArgumentException("Private research artifacts require the authenticated research endpoint")
