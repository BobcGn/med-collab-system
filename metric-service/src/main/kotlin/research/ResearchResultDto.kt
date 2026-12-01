package com.example.research

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject

internal val researchJson = Json { explicitNulls = true; encodeDefaults = true }

@Serializable
data class ResearchMeasurements(
    val foregroundPixels: Int,
    val foregroundAreaPx2: Int,
    val widthPx: Int,
    val heightPx: Int,
    val meanForegroundProbability: Double?,
    val confidence: Double? = null,
    val confidenceCalibrated: Boolean = false,
    val estimatedSizeMm: Double? = null,
    val pixelSpacingMm: Double? = null,
    val physicalAreaMm2: Double? = null,
)

@Serializable
data class ResearchModel(
    val architectureId: String, val routingMode: String, val experiment: String, val seed: Int,
    val checkpointEpoch: Int, val checkpointSha256: String, val trainingSourceSha256: String,
    val trainingManifestSha256: String, val bundleManifestSha256: String, val device: String,
    val dtype: String, val inferenceBatchSize: Int, val singleImagePolicy: String,
    val intendedUse: String = "research", val minRegionPixels: Int = 64,
)

@Serializable
data class ResearchArtifact(
    val id: String, val kind: String, val mimeType: String, val sha256: String,
    val bytes: Long, val rasterSha256: String? = null,
)

@Serializable
data class ResearchQuality(val status: String, val reason: String)

@Serializable
data class ResearchError(val code: String, val message: String)

@Serializable
data class ResearchAssociationEvent(
    val id: String, val actorId: String, val previousPatientId: String?, val patientId: String?,
    val createdAt: String,
)

@Serializable
data class ResearchResult(
    val id: String, val status: String, val createdAt: String, val updatedAt: String,
    val originalWidth: Int, val originalHeight: Int, val sourceImageSha256: String,
    val artifacts: List<ResearchArtifact>, val patientId: String? = null,
    val model: ResearchModel? = null, val measurements: ResearchMeasurements? = null,
    val qualityGate: ResearchQuality? = null, val source: JsonObject? = null,
    val error: ResearchError? = null, val intendedUse: String = "research",
    val imageType: String = "ULTRASOUND", val geometryUnit: String = "px",
    val areaUnit: String = "px²", val associationEvents: List<ResearchAssociationEvent> = emptyList(),
)

@Serializable
internal data class ResearchSegmentRequest(val imageDataUrl: String)

@Serializable
internal data class ResearchAssociationRequest(val patientId: String?)

@Serializable
data class ResearchTestPatient(val id: String, val hospitalId: String, val label: String)

class ResearchFailure(val status: Int, val code: String, override val message: String) : RuntimeException(message)
internal fun invalidRequest(): Nothing = throw ResearchFailure(400, "INVALID_RESEARCH_REQUEST", "Invalid research request")
internal fun missingResult(): Nothing = throw ResearchFailure(404, "RESEARCH_RESULT_NOT_FOUND", "Research result not found")
internal fun integrityFailure(): Nothing = throw ResearchFailure(409, "ARTIFACT_INTEGRITY_ERROR", "Private artifact integrity check failed")
internal fun unavailable(): Nothing = throw ResearchFailure(503, "RESEARCH_MODEL_UNAVAILABLE", "Research model is unavailable")
internal fun contractFailure(): Nothing = throw ResearchFailure(502, "SEGMENTATION_CONTRACT_MISMATCH", "Segmentation response contract mismatch")
