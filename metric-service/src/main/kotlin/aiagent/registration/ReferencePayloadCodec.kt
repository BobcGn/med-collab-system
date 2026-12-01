package aiagent.registration

import aiagent.tools.GeneratedReportPayload
import aiagent.tools.toolJson
import java.security.MessageDigest

/**
 * Canonical serialization and hashing for reference report versions.
 *
 * `toolJson` uses a fixed configuration (encodeDefaults, prettyPrint), so the same
 * payload value always produces the same bytes on this code path.
 */
internal object ReferencePayloadCodec {
    fun canonical(payload: GeneratedReportPayload): String =
        toolJson.encodeToString(GeneratedReportPayload.serializer(), payload)

    fun sha256(text: String): String =
        MessageDigest.getInstance("SHA-256")
            .digest(text.toByteArray(Charsets.UTF_8))
            .joinToString("") { byte -> "%02x".format(byte) }
}
