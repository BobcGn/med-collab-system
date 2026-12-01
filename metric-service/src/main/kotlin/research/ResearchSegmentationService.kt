package com.example.research

import com.example.database.repository.ResearchRepository
import kotlinx.serialization.json.*
import java.io.ByteArrayInputStream
import java.time.Instant
import java.util.Base64
import java.util.UUID
import javax.imageio.ImageIO
import javax.imageio.stream.MemoryCacheImageInputStream

private fun JsonObject.obj(key: String) = this[key] as? JsonObject ?: contractFailure()
private fun JsonObject.str(key: String): String {
    val value = this[key] as? JsonPrimitive ?: contractFailure()
    if (!value.isString) contractFailure()
    return value.content
}
private fun JsonObject.integer(key: String): Int {
    val value = this[key] as? JsonPrimitive ?: contractFailure()
    if (value.isString) contractFailure()
    return value.intOrNull ?: contractFailure()
}
private fun JsonObject.number(key: String): Double {
    val value = this[key] as? JsonPrimitive ?: contractFailure()
    if (value.isString) contractFailure()
    val result = value.doubleOrNull ?: contractFailure()
    if (!result.isFinite()) contractFailure()
    return result
}
private fun JsonObject.mustNull(key: String) { if (!containsKey(key) || this[key] != JsonNull) contractFailure() }
private fun JsonObject.exactKeys(vararg keys: String) { if (this.keys != keys.toSet()) contractFailure() }

internal data class ResearchRaster(val width: Int, val height: Int, val image: java.awt.image.BufferedImage)
internal fun decodeResearchRaster(bytes: ByteArray): ResearchRaster {
    MemoryCacheImageInputStream(ByteArrayInputStream(bytes)).use { stream ->
        val reader = ImageIO.getImageReaders(stream).asSequence().firstOrNull() ?: invalidRequest()
        try {
            reader.input = stream
            if (reader.formatName.lowercase() !in setOf("png", "jpeg", "jpg")) invalidRequest()
            val width = reader.getWidth(0); val height = reader.getHeight(0)
            if (width !in 1..4096 || height !in 1..4096 || width.toLong() * height > 16_777_216) invalidRequest()
            return ResearchRaster(width, height, reader.read(0))
        } catch (failure: ResearchFailure) { throw failure }
        catch (_: Exception) { invalidRequest() }
        finally { reader.dispose() }
    }
}

internal class ResearchSegmentationService(
    private val settings: ResearchSettings,
    private val repository: ResearchRepository,
    private val artifacts: ResearchArtifactService,
) {
    private val http = ResearchTrustedHttp()
    private val patients = ResearchPatientValidator(settings)
    fun list(identity: ResearchIdentity) = repository.list(identity)
    fun get(identity: ResearchIdentity, id: String) = repository.get(identity, canonicalResearchId(id))
    fun artifact(identity: ResearchIdentity, id: String): Pair<ResearchArtifact, ByteArray> {
        val info = repository.artifact(identity, canonicalResearchId(id))
        return info to artifacts.read(info)
    }
    suspend fun testPatients(identity: ResearchIdentity, bearer: String) = settings.approvedTestPatients
        .filter { it.first == identity.hospitalId }.map { patients.validate(identity, it.second, bearer) }
    suspend fun bind(identity: ResearchIdentity, id: String, patientId: String?, bearer: String): ResearchResult {
        get(identity, id)
        if (patientId != null) patients.validate(identity, canonicalResearchId(patientId), bearer)
        return repository.bind(identity, id, patientId)
    }
    fun delete(identity: ResearchIdentity, id: String) {
        repository.delete(identity, canonicalResearchId(id)) { current ->
            current.forEach { artifacts.read(it) }
            current.forEach { artifacts.delete(it) }
        }
    }
    suspend fun segment(identity: ResearchIdentity, input: String): ResearchResult {
        if (input.length > 16 * 1024 * 1024) invalidRequest()
        val match = Regex("^data:(image/(?:png|jpeg));base64,([A-Za-z0-9+/=]+)$").matchEntire(input) ?: invalidRequest()
        val bytes = try { Base64.getDecoder().decode(match.groupValues[2]) } catch (_: Exception) { invalidRequest() }
        if (bytes.size > 10 * 1024 * 1024) invalidRequest()
        val image = decodeResearchRaster(bytes)
        val original = artifacts.write(bytes, "original", match.groupValues[1])
        val now = Instant.now().toString()
        val initial = ResearchResult(UUID.randomUUID().toString(), "pending", now, now, image.width, image.height,
            researchSha256(bytes), listOf(original))
        try { repository.create(identity, initial) }
        catch (failure: Exception) {
            artifacts.delete(original)
            throw failure
        }
        val added = mutableListOf<ResearchArtifact>()
        try {
            if (!settings.enabled || settings.internalToken.length < 32) unavailable()
            val body = buildJsonObject { put("image_data_url", input) }.toString()
            val response = http.request(settings.segmentationUrl, "/api/v1/research/segment", "X-Research-Service-Token", settings.internalToken, body)
            if (response.statusCode() != 200) {
                if (response.statusCode() == 422) throw ResearchFailure(400, "INVALID_RESEARCH_REQUEST", "Image is not supported for research segmentation")
                unavailable()
            }
            val source = try { researchJson.parseToJsonElement(response.body()).jsonObject } catch (_: Exception) { contractFailure() }
            source.exactKeys("schema_version", "intended_use", "image_type", "input_sha256", "original_size", "model", "processing", "measurements", "quality_gate", "status", "regions", "artifacts")
            if (source.integer("schema_version") != 1 || source.str("intended_use") != "research" ||
                source.str("image_type") != "ULTRASOUND" || source.str("input_sha256") != initial.sourceImageSha256) contractFailure()
            val size = source.obj("original_size")
            size.exactKeys("width", "height")
            if (size.integer("width") != image.width || size.integer("height") != image.height) contractFailure()
            val processing = source.obj("processing")
            processing.exactKeys("probability_threshold", "min_region_pixels", "connectivity", "resolution")
            if (processing.number("probability_threshold") != .5 || processing.integer("min_region_pixels") != 64 ||
                processing.integer("connectivity") != 4 || processing.str("resolution") != "original_image") contractFailure()
            val model = validateModel(source.obj("model"))
            val m = source.obj("measurements")
            m.exactKeys("foreground_pixels", "foreground_area_px2", "width_px", "height_px", "mean_foreground_probability", "calibrated_confidence", "confidence_calibrated", "estimated_size_mm", "pixel_spacing_mm", "physical_area_mm2")
            listOf("calibrated_confidence", "estimated_size_mm", "pixel_spacing_mm", "physical_area_mm2").forEach { m.mustNull(it) }
            if (m["confidence_calibrated"] != JsonPrimitive(false)) contractFailure()
            val count = m.integer("foreground_pixels")
            if (count !in 0..(image.width * image.height) || m.integer("foreground_area_px2") != count) contractFailure()
            val mean = if (m["mean_foreground_probability"] == JsonNull) null else m.number("mean_foreground_probability")
            if ((count == 0) != (mean == null) || mean != null && mean !in 0.0..1.0) contractFailure()
            val measurement = ResearchMeasurements(count, count, m.integer("width_px"), m.integer("height_px"), mean)
            validateRegions(source["regions"] as? JsonArray ?: contractFailure(), count, image)
            val blobs = source.obj("artifacts")
            blobs.exactKeys("mask", "overlay")
            for (kind in listOf("mask", "overlay")) {
                val item = blobs.obj(kind)
                if (kind == "mask") item.exactKeys("mime_type", "base64", "sha256", "raster_sha256")
                else item.exactKeys("mime_type", "base64", "sha256")
                if (item.str("mime_type") != "image/png") contractFailure()
                val blob = try { Base64.getDecoder().decode(item.str("base64")) } catch (_: Exception) { contractFailure() }
                if (researchSha256(blob) != item.str("sha256")) contractFailure()
                val raster = try { decodeResearchRaster(blob) } catch (_: Exception) { contractFailure() }
                if (raster.width != image.width || raster.height != image.height) contractFailure()
                val rasterSha = if (kind == "mask") validateMask(raster, count, measurement) else null
                if (kind == "mask" && rasterSha != item.str("raster_sha256")) contractFailure()
                added += artifacts.write(blob, kind, "image/png", rasterSha)
            }
            val q = source.obj("quality_gate")
            q.exactKeys("status", "reason")
            val quality = ResearchQuality(q.str("status"), q.str("reason"))
            val status = source.str("status")
            if (mapOf("PASS" to "completed", "LIMITED" to "limited", "FAIL" to "failed")[quality.status] != status ||
                (count == 0 && quality.status != "FAIL")) contractFailure()
            val safeSource = JsonObject(source + ("artifacts" to buildJsonObject {
                for ((key, value) in blobs) put(key, JsonObject(value.jsonObject.filterKeys { it != "base64" }))
            }))
            return repository.complete(identity, initial.copy(status = status, model = model, measurements = measurement,
                qualityGate = quality, artifacts = initial.artifacts + added, source = safeSource), added)
        } catch (failure: Exception) {
            added.forEach { artifacts.delete(it) }
            val safe = failure as? ResearchFailure ?: ResearchFailure(503, "RESEARCH_MODEL_UNAVAILABLE", "Research segmentation unavailable")
            return repository.complete(identity, initial.copy(status = "failed", error = ResearchError(safe.code, safe.message)), emptyList())
        }
    }
    private fun validateModel(m: JsonObject): ResearchModel {
        m.exactKeys("name", "version", "backend", "device", "input_height", "input_width", "in_channels", "output_classes", "weights_loaded", "intended_use", "bundle_manifest_sha256", "supported_image_types", "architecture_id", "routing_mode", "experiment", "seed", "checkpoint_epoch", "checkpoint_sha256", "training_source_sha256", "training_manifest_sha256", "dtype", "min_region_pixels", "inference_batch_size", "single_image_policy")
        if (m.str("name") != "moe-unet-E3-seed42-research" || m.str("version") != "research-1d6e1fed9338eb17" ||
            m.str("backend") != "torch_unet" || m.integer("input_height") != 256 || m.integer("input_width") != 256 ||
            m.integer("in_channels") != 1 || m.integer("output_classes") != 1 ||
            m["supported_image_types"] != JsonArray(listOf(JsonPrimitive("ULTRASOUND")))) contractFailure()
        if (m.str("architecture_id") != "moe_unet_soft_v1" || m.str("routing_mode") != "dynamic_soft" || m.str("experiment") != "E3" ||
            m.integer("seed") != 42 || m.integer("checkpoint_epoch") != 29 || m.str("device") != "mps" || m.str("dtype") != "float32" ||
            m.integer("min_region_pixels") != 64 || m.str("intended_use") != "research" || m["weights_loaded"] != JsonPrimitive(true) ||
            m.integer("inference_batch_size") != 2 || m.str("single_image_policy") != "duplicate_single_return_first" ||
            m.str("checkpoint_sha256") != "e25d0e0ebd3d255dc4f95b4fc74d15ebfe58332fe833a1654f5727992dc3eecd" ||
            m.str("training_source_sha256") != "9ab10530d4816d26f25ec3540bd8ae54969163750fc3ae02551cbb78de5482c7" ||
            m.str("training_manifest_sha256") != "358a8a8bd19404fa1f4aca24fa9b2e95394a83e5d1cbc3e9306fa8ed503177b0" ||
            m.str("bundle_manifest_sha256") != "1d6e1fed9338eb1735fe3a442b1626f7fc0f7a9b06048caf53815f2eadc37669") contractFailure()
        return ResearchModel(m.str("architecture_id"), m.str("routing_mode"), m.str("experiment"), m.integer("seed"),
            m.integer("checkpoint_epoch"), m.str("checkpoint_sha256"), m.str("training_source_sha256"),
            m.str("training_manifest_sha256"), m.str("bundle_manifest_sha256"), m.str("device"), m.str("dtype"),
            m.integer("inference_batch_size"), m.str("single_image_policy"))
    }
    private fun validateRegions(regions: JsonArray, count: Int, image: ResearchRaster) {
        var total = 0L
        for (value in regions) {
            val r = value as? JsonObject ?: contractFailure()
            r.exactKeys("region_id", "class_name", "label", "location", "coverage_percent", "pixel_count", "width_px", "height_px", "mean_foreground_probability", "calibrated_confidence", "confidence_calibrated", "estimated_size_mm", "physical_area_mm2", "bounding_box", "contour")
            if (r.str("class_name") != "target_region" || r.str("label") != "ultrasound-target-region" ||
                r.integer("pixel_count") < 64 || r.integer("width_px") !in 1..image.width || r.integer("height_px") !in 1..image.height ||
                r.number("mean_foreground_probability") !in 0.0..1.0 || r["confidence_calibrated"] != JsonPrimitive(false)) contractFailure()
            listOf("calibrated_confidence", "estimated_size_mm", "physical_area_mm2").forEach { r.mustNull(it) }
            total += r.integer("pixel_count")
        }
        if (total != count.toLong()) contractFailure()
    }
    private fun validateMask(raster: ResearchRaster, count: Int, m: ResearchMeasurements): String {
        val pixels = ByteArray(raster.width * raster.height)
        var actual = 0; var minX = raster.width; var minY = raster.height; var maxX = -1; var maxY = -1
        for (y in 0 until raster.height) for (x in 0 until raster.width) {
            val rgb = raster.image.getRGB(x, y)
            if (rgb != -16777216 && rgb != -1) contractFailure()
            if (rgb == -1) {
                pixels[y * raster.width + x] = 1; actual++
                minX = minOf(minX, x); minY = minOf(minY, y); maxX = maxOf(maxX, x); maxY = maxOf(maxY, y)
            }
        }
        val width = if (actual == 0) 0 else maxX - minX + 1
        val height = if (actual == 0) 0 else maxY - minY + 1
        if (actual != count || width != m.widthPx || height != m.heightPx) contractFailure()
        return researchSha256("mask-u8-v1:${raster.height}:${raster.width}:".toByteArray(Charsets.US_ASCII) + pixels)
    }
}
