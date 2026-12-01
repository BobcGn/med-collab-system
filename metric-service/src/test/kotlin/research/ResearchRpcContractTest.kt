package com.example.research

import com.example.database.repository.ResearchRepository
import com.sun.net.httpserver.HttpServer
import database.table.ResearchArtifacts
import database.table.ResearchAssociationEvents
import database.table.ResearchResults
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.*
import org.jetbrains.exposed.sql.Database
import org.jetbrains.exposed.sql.SchemaUtils
import org.jetbrains.exposed.sql.transactions.transaction
import java.awt.image.BufferedImage
import java.io.ByteArrayOutputStream
import java.net.InetSocketAddress
import java.nio.file.Files
import java.util.Base64
import java.util.UUID
import javax.imageio.ImageIO
import kotlin.test.*

class ResearchRpcContractTest {
    @Test fun sourceNullsCanonicalMaskAndFailureHistoryAreValidated() = runBlocking {
        Database.connect("jdbc:h2:mem:${UUID.randomUUID()};MODE=MySQL;DB_CLOSE_DELAY=-1", driver = "org.h2.Driver")
        transaction { SchemaUtils.create(ResearchResults, ResearchArtifacts, ResearchAssociationEvents) }
        val root = Files.createTempDirectory("research-contract-software-test-").toRealPath()
        fun png(image: BufferedImage) = ByteArrayOutputStream().use { out -> ImageIO.write(image, "png", out); out.toByteArray() }
        val original = png(BufferedImage(16, 16, BufferedImage.TYPE_INT_RGB))
        val maskImage = BufferedImage(16, 16, BufferedImage.TYPE_BYTE_GRAY)
        val binary = ByteArray(256)
        for (y in 4..11) for (x in 4..11) { maskImage.raster.setSample(x, y, 0, 255); binary[y * 16 + x] = 1 }
        val mask = png(maskImage)
        val canonical = researchSha256("mask-u8-v1:16:16:".toByteArray() + binary)
        fun blob(bytes: ByteArray, raster: String? = null) = buildJsonObject {
            put("mime_type", "image/png"); put("base64", Base64.getEncoder().encodeToString(bytes)); put("sha256", researchSha256(bytes))
            if (raster != null) put("raster_sha256", raster)
        }
        var upstreamStatus = 200
        var invalidConfidence = false
        var calls = 0
        var beforeResponse: (() -> Unit)? = null
        val fixture = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0)
        fixture.createContext("/api/v1/research/segment") { exchange ->
            calls++
            beforeResponse?.invoke()
            val model = buildJsonObject {
                put("name", "moe-unet-E3-seed42-research"); put("version", "research-1d6e1fed9338eb17"); put("backend", "torch_unet")
                put("input_height",256); put("input_width",256); put("in_channels",1); put("output_classes",1)
                put("supported_image_types",JsonArray(listOf(JsonPrimitive("ULTRASOUND"))))
                put("architecture_id", "moe_unet_soft_v1"); put("routing_mode", "dynamic_soft"); put("experiment", "E3")
                put("seed", 42); put("checkpoint_epoch", 29); put("device", "mps"); put("dtype", "float32")
                put("min_region_pixels", 64); put("intended_use", "research"); put("weights_loaded", true)
                put("inference_batch_size", 2); put("single_image_policy", "duplicate_single_return_first")
                put("checkpoint_sha256", "e25d0e0ebd3d255dc4f95b4fc74d15ebfe58332fe833a1654f5727992dc3eecd")
                put("training_source_sha256", "9ab10530d4816d26f25ec3540bd8ae54969163750fc3ae02551cbb78de5482c7")
                put("training_manifest_sha256", "358a8a8bd19404fa1f4aca24fa9b2e95394a83e5d1cbc3e9306fa8ed503177b0")
                put("bundle_manifest_sha256", "1d6e1fed9338eb1735fe3a442b1626f7fc0f7a9b06048caf53815f2eadc37669")
            }
            val response = buildJsonObject {
                put("schema_version", 1); put("intended_use", "research"); put("image_type", "ULTRASOUND")
                put("input_sha256", researchSha256(original)); put("original_size", buildJsonObject { put("width",16); put("height",16) })
                put("model", model)
                put("processing", buildJsonObject { put("probability_threshold", .5); put("min_region_pixels",64); put("connectivity",4); put("resolution","original_image") })
                put("measurements", buildJsonObject {
                    put("foreground_pixels",64); put("foreground_area_px2",64); put("width_px",8); put("height_px",8); put("mean_foreground_probability",.83)
                    put("calibrated_confidence", if (invalidConfidence) JsonPrimitive(.95) else JsonNull)
                    put("confidence_calibrated",false); put("estimated_size_mm",JsonNull); put("pixel_spacing_mm",JsonNull); put("physical_area_mm2",JsonNull)
                })
                put("quality_gate",buildJsonObject { put("status","PASS"); put("reason","Synthetic software fixture, not model evidence") })
                put("status","completed"); put("regions",buildJsonArray {
                    add(buildJsonObject {
                        put("region_id","synthetic-region"); put("class_name","target_region"); put("label","ultrasound-target-region"); put("location","synthetic fixture")
                        put("coverage_percent",25.0); put("pixel_count",64); put("width_px",8); put("height_px",8); put("mean_foreground_probability",.83)
                        put("calibrated_confidence",JsonNull); put("confidence_calibrated",false); put("estimated_size_mm",JsonNull); put("physical_area_mm2",JsonNull)
                        put("bounding_box",buildJsonObject { put("left_percent",25.0); put("top_percent",25.0); put("width_percent",50.0); put("height_percent",50.0) })
                        put("contour",JsonArray(emptyList()))
                    })
                })
                put("artifacts",buildJsonObject { put("mask",blob(mask,canonical)); put("overlay",blob(original)) })
            }.toString().toByteArray()
            exchange.sendResponseHeaders(upstreamStatus,response.size.toLong()); exchange.responseBody.use { it.write(response) }
        }
        fixture.start()
        try {
            val settings = ResearchSettings(enabled=true, segmentationUrl="http://127.0.0.1:${fixture.address.port}", internalToken="synthetic-internal-rpc-token-not-production")
            val repository = ResearchRepository(); val store = ResearchArtifactService(root)
            val service = ResearchSegmentationService(settings,repository,store)
            val owner = ResearchIdentity(UUID.randomUUID().toString(),"H1")
            val input = "data:image/png;base64," + Base64.getEncoder().encodeToString(original)
            val success = service.segment(owner,input)
            assertEquals("completed",success.status); assertEquals(3,success.artifacts.size)
            assertEquals(canonical,success.artifacts.single { it.kind=="mask" }.rasterSha256)
            assertNull(success.measurements!!.confidence); assertEquals(.83,success.measurements!!.meanForegroundProbability)
            assertNull(success.source!!["artifacts"]!!.jsonObject["mask"]!!.jsonObject["base64"])
            invalidConfidence = true
            val mismatch = service.segment(owner,input)
            assertEquals("SEGMENTATION_CONTRACT_MISMATCH",mismatch.error?.code)
            assertEquals(1,mismatch.artifacts.size); assertNull(mismatch.measurements)
            upstreamStatus = 503
            val unavailable = service.segment(owner,input)
            assertEquals("RESEARCH_MODEL_UNAVAILABLE",unavailable.error?.code)
            assertEquals(3,repository.list(owner).size)
            val before = calls
            service.bind(owner,success.id,null,"synthetic-bearer")
            assertEquals(before,calls)
            assertEquals(success.sourceImageSha256,service.get(owner,success.id).sourceImageSha256)
            upstreamStatus = 200; invalidConfidence = false
            beforeResponse = {
                val pending = repository.list(owner).single { it.status == "pending" }
                service.delete(owner,pending.id)
            }
            assertEquals(404,assertFailsWith<ResearchFailure> { service.segment(owner,input) }.status)
            assertEquals(3,repository.list(owner).size)
            Files.list(root).use { paths -> assertEquals(5L,paths.filter { it.fileName.toString().endsWith(".bin") }.count(),"Losing completion must remove its newly generated blobs") }
        } finally { fixture.stop(0); root.toFile().deleteRecursively() }
    }
}
