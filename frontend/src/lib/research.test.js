// Synthetic unit fixtures only. Never imported by the page; no images/models/services are run here.
import test from 'node:test'
import assert from 'node:assert/strict'
import { createHash, webcrypto } from 'node:crypto'
import { createResearchApi, ResearchApiError } from './researchApi.js'
import {
  assertResearchAssociationResult, assertResearchDataUrl, assertResearchPatients, assertResearchResult, assertResearchUploadResult,
  MAX_RESEARCH_UPLOAD_BYTES, ResearchContractError, validateResearchFile,
} from './researchContract.js'
import {
  assertMaskMeasurements, assertMaskPngHeader, canonicalMaskSha256, decodeBinaryMask,
  originalPixelAt, renderResearchRaster, researchRasterBlob, researchSha256, verifyResearchBlob,
} from './researchPixels.js'

const ID = '10000000-0000-4000-8000-000000000001'
const PATIENT = '20000000-0000-4000-8000-000000000001'
const ORIGINAL = '30000000-0000-4000-8000-000000000001'
const MASK = '30000000-0000-4000-8000-000000000002'
const sha = (value) => createHash('sha256').update(value).digest('hex')
const checkpointSha = 'e25d0e0ebd3d255dc4f95b4fc74d15ebfe58332fe833a1654f5727992dc3eecd'
const imageDataUrl = 'data:image/png;base64,AQID'

function fixture() {
  const model = {
    architectureId: 'moe_unet_soft_v1', routingMode: 'dynamic_soft', experiment: 'E3', seed: 42,
    checkpointEpoch: 29, checkpointSha256: checkpointSha,
    trainingSourceSha256: '9ab10530d4816d26f25ec3540bd8ae54969163750fc3ae02551cbb78de5482c7',
    trainingManifestSha256: '358a8a8bd19404fa1f4aca24fa9b2e95394a83e5d1cbc3e9306fa8ed503177b0',
    bundleManifestSha256: '1d6e1fed9338eb1735fe3a442b1626f7fc0f7a9b06048caf53815f2eadc37669', device: 'mps', dtype: 'float32',
    inferenceBatchSize: 2, singleImagePolicy: 'duplicate_single_return_first', intendedUse: 'research', minRegionPixels: 64,
  }
  return {
    id: ID, status: 'completed', createdAt: '2026-01-01T00:00:00Z', updatedAt: '2026-01-01T00:00:00Z',
    originalWidth: 3, originalHeight: 2, sourceImageSha256: sha('synthetic-unit-original'),
    artifacts: [
      { id: ORIGINAL, kind: 'original', mimeType: 'image/png', sha256: sha('synthetic-unit-original'), bytes: 3, rasterSha256: null },
      { id: MASK, kind: 'mask', mimeType: 'image/png', sha256: sha('synthetic-unit-mask'), bytes: 3, rasterSha256: sha('synthetic-unit-raster') },
    ],
    patientId: null, model,
    measurements: {
      foregroundPixels: 2, foregroundAreaPx2: 2, widthPx: 2, heightPx: 1,
      meanForegroundProbability: 0.834567890123, confidence: null, confidenceCalibrated: false,
      estimatedSizeMm: null, pixelSpacingMm: null, physicalAreaMm2: null,
    },
    qualityGate: { status: 'PASS', reason: 'Synthetic contract fixture, not model output' },
    source: {
      input_sha256: sha('synthetic-unit-original'), original_size: { width: 3, height: 2 },
      model: {
        architecture_id: model.architectureId, routing_mode: model.routingMode, experiment: model.experiment,
        seed: model.seed, checkpoint_epoch: model.checkpointEpoch, checkpoint_sha256: model.checkpointSha256,
        training_source_sha256: model.trainingSourceSha256, training_manifest_sha256: model.trainingManifestSha256,
        bundle_manifest_sha256: model.bundleManifestSha256, device: model.device, dtype: model.dtype,
        inference_batch_size: model.inferenceBatchSize, single_image_policy: model.singleImagePolicy,
        intended_use: model.intendedUse, min_region_pixels: model.minRegionPixels,
      },
    },
    error: null, intendedUse: 'research', imageType: 'ULTRASOUND', geometryUnit: 'px', areaUnit: 'px²', associationEvents: [],
  }
}
function failedFixture() {
  const value = fixture()
  return { ...value, status: 'failed', artifacts: [value.artifacts[0]], model: null, measurements: null, qualityGate: null, source: null, error: { code: 'RESEARCH_MODEL_UNAVAILABLE', message: 'Synthetic model-unavailable fixture' } }
}
const json = (value, status = 200) => new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json' } })
function transport(fetchImpl, overrides = {}) {
  return createResearchApi({ sessionKey: 'test-session', getSession: () => 'test-session', getToken: () => 'unit-token', subscribeAuth: () => () => {}, fetchImpl, baseUrl: 'https://unit.invalid/metric/research', ...overrides })
}

// Contract/null and adverse-history behavior (not C1 runtime acceptance).
test('valid snapshot is returned unchanged, preserving every null and mean precision', () => {
  const value = fixture()
  assert.equal(assertResearchResult(value), value)
  assert.equal(value.measurements.meanForegroundProbability, 0.834567890123)
  for (const key of ['confidence', 'estimatedSizeMm', 'pixelSpacingMm', 'physicalAreaMm2']) assert.equal(value.measurements[key], null)
})

test('empty quality-failed mask and model-error record are distinct, both retained', () => {
  const empty = fixture()
  empty.status = 'failed'
  empty.qualityGate.status = 'FAIL'
  Object.assign(empty.measurements, { foregroundPixels: 0, foregroundAreaPx2: 0, widthPx: 0, heightPx: 0, meanForegroundProbability: null })
  assert.equal(assertResearchResult(empty), empty)
  assert.equal(empty.artifacts[1].kind, 'mask')
  const failed = failedFixture()
  assert.equal(assertResearchResult(failed), failed)
  assert.equal(failed.artifacts.some((artifact) => artifact.kind === 'mask'), false)
})

test('uploaded byte SHA must match the returned record, including failed-record payloads', () => {
  const value = fixture()
  assert.equal(assertResearchUploadResult(value, value.sourceImageSha256), value)
  assert.throws(() => assertResearchUploadResult(value, sha('another-upload')), /uploaded image/)
  assert.throws(() => assertResearchUploadResult(failedFixture(), sha('another-upload')), /uploaded image/)
})

test('association changes only binding/update/audit, with an actual new transition event', () => {
  const previous = fixture()
  const next = structuredClone(previous)
  next.patientId = PATIENT
  next.updatedAt = '2026-01-02T00:00:00Z'
  next.associationEvents.push({ id: '40000000-0000-4000-8000-000000000001', actorId: 'unit-actor', previousPatientId: null, patientId: PATIENT, createdAt: next.updatedAt })
  assert.equal(assertResearchAssociationResult(previous, next, PATIENT), next)
  next.model = Object.fromEntries(Object.entries(next.model).reverse())
  assertResearchAssociationResult(previous, next, PATIENT) // JSON key ordering is not a change of identity.
  const changedMean = structuredClone(next); changedMean.measurements.meanForegroundProbability = 0.9
  assert.throws(() => assertResearchAssociationResult(previous, changedMean, PATIENT), /immutable measurements/)
  const noAudit = structuredClone(next); noAudit.associationEvents = []
  assert.throws(() => assertResearchAssociationResult(previous, noAudit, PATIENT), /audit missing/)
  const wrongTransition = structuredClone(next); wrongTransition.associationEvents[0].previousPatientId = PATIENT
  assert.throws(() => assertResearchAssociationResult(previous, wrongTransition, PATIENT), /audit transition/)
})

test('required-nullable fields missing are errors, never defaulted', () => {
  for (const key of ['patientId', 'model', 'measurements', 'qualityGate', 'source', 'error', 'associationEvents']) {
    const value = fixture(); delete value[key]
    assert.throws(() => assertResearchResult(value), ResearchContractError, key)
  }
  for (const key of ['meanForegroundProbability', 'confidence', 'confidenceCalibrated', 'estimatedSizeMm', 'pixelSpacingMm', 'physicalAreaMm2', 'widthPx', 'heightPx']) {
    const value = fixture(); delete value.measurements[key]
    assert.throws(() => assertResearchResult(value), ResearchContractError, key)
  }
  const value = fixture(); delete value.artifacts[0].rasterSha256
  assert.throws(() => assertResearchResult(value), ResearchContractError)
})

test('reject uncalibrated physical zeros, invented confidence, non-finite/coerced values', () => {
  for (const [key, wrong] of [
    ['confidence', 0.95], ['estimatedSizeMm', 0], ['physicalAreaMm2', 0], ['pixelSpacingMm', 0],
    ['meanForegroundProbability', null], ['meanForegroundProbability', NaN], ['meanForegroundProbability', Infinity],
    ['meanForegroundProbability', 1.1], ['foregroundPixels', '2'], ['widthPx', null],
  ]) {
    const value = fixture(); value.measurements[key] = wrong
    assert.throws(() => assertResearchResult(value), ResearchContractError, key)
  }
})

test('reject wrong modality, units, model, source/image/artifact identity and embedded image/path', () => {
  const edits = [
    (v) => { v.intendedUse = 'clinical' }, (v) => { v.imageType = 'CT' }, (v) => { v.geometryUnit = 'mm' },
    (v) => { v.model.device = 'cpu' }, (v) => { v.model.dtype = 'float16' },
    (v) => { v.model.seed = 43 }, (v) => { v.model.checkpointEpoch = 30 },
    (v) => { v.model.checkpointSha256 = sha('wrong-checkpoint') }, (v) => { v.model.bundleManifestSha256 = 'missing' },
    (v) => { v.model.bundleManifestSha256 = sha('different-bundle') },
    (v) => { v.status = 'failed'; v.qualityGate.status = 'FAIL'; Object.assign(v.measurements, { foregroundPixels: 0, foregroundAreaPx2: 0, widthPx: null, heightPx: null, meanForegroundProbability: null }) },
    (v) => { v.model.inferenceBatchSize = 1 }, (v) => { v.model.singleImagePolicy = 'batch1' },
    (v) => { v.source.input_sha256 = sha('other-source') }, (v) => { v.source.original_size.width = 2 },
    (v) => { v.source.model.bundle_manifest_sha256 = sha('other-manifest') },
    (v) => { v.artifacts[0].sha256 = sha('other-image') },
    (v) => { v.source.artifacts = { mask: { base64: 'AQID' } } },
    (v) => { v.source.weights_path = '/private/unit/weights' },
    (v) => { v.source.image = 'data:image/png;base64,AQID' },
  ]
  for (const edit of edits) { const value = fixture(); edit(value); assert.throws(() => assertResearchResult(value), ResearchContractError) }
})

test('allowlist is explicit and may be empty; uploads reject wrong MIME/size without conversion', () => {
  assert.deepEqual(assertResearchPatients([]), [])
  assert.throws(() => assertResearchPatients({ patients: [] }), ResearchContractError)
  assertResearchPatients([{ id: PATIENT, hospitalId: 'hospital-unit', label: '获批虚构测试记录' }])
  validateResearchFile({ type: 'image/jpeg', size: MAX_RESEARCH_UPLOAD_BYTES })
  for (const file of [{ type: 'image/svg+xml', size: 1 }, { type: 'image/png', size: MAX_RESEARCH_UPLOAD_BYTES + 1 }, { type: 'image/png', size: 0 }]) assert.throws(() => validateResearchFile(file))
  assert.equal(assertResearchDataUrl(imageDataUrl), imageDataUrl)
  assert.throws(() => assertResearchDataUrl('data:image/svg+xml;base64,AQID'))
  assert.throws(() => assertResearchDataUrl('data:image/png;base64,AQI'))
})

// Pixel logic uses synthetic non-square 3x2 rasters, not a deployed model or B1–B4 browser proof.
const binaryRgba = (mask) => new Uint8ClampedArray(mask.flatMap((value) => [value * 255, value * 255, value * 255, 255]))

test('canonical SHA is exactly ASCII H:W prefix + C-order uint8 0/1, not PNG/file bytes', async () => {
  const mask = new Uint8Array([1, 0, 0, 0, 1, 1])
  const expected = sha(Buffer.concat([Buffer.from('mask-u8-v1:2:3:', 'ascii'), Buffer.from(mask)]))
  assert.equal(await canonicalMaskSha256(mask, 3, 2, webcrypto.subtle), expected)
  assert.notEqual(await canonicalMaskSha256(mask, 2, 3, webcrypto.subtle), expected)
  assert.notEqual(expected, sha(binaryRgba([...mask])))
  await assert.rejects(canonicalMaskSha256(new Uint8Array([0, 255]), 2, 1, webcrypto.subtle))
  await assert.rejects(canonicalMaskSha256(mask, 3, 3, webcrypto.subtle))
})

test('blob byte SHA, MIME and byte count verified, Crypto absence is explicit', async () => {
  const blob = new Blob(['unit-original'], { type: 'image/png' })
  const artifact = { bytes: blob.size, mimeType: 'image/png', sha256: sha('unit-original') }
  assert.equal((await verifyResearchBlob(blob, artifact)).sha256, artifact.sha256)
  await assert.rejects(verifyResearchBlob(blob, { ...artifact, bytes: 1 }), /字节数/)
  await assert.rejects(verifyResearchBlob(blob, { ...artifact, mimeType: 'image/jpeg' }), /MIME/)
  await assert.rejects(verifyResearchBlob(blob, { ...artifact, sha256: sha('corrupt') }), /SHA-256/)
  await assert.rejects(researchSha256(new Uint8Array([1]), null), /Web Crypto 不可用/)
})

test('display copy strips only EXIF auto-orientation metadata; compressed raster/raw bytes remain unchanged', async () => {
  const jpeg = new Uint8Array([255, 216, 255, 225, 0, 10, 69, 120, 105, 102, 0, 0, 7, 8, 255, 218, 0, 2, 11, 12, 255, 217])
  const original = new Uint8Array(jpeg)
  const display = new Uint8Array(await researchRasterBlob(jpeg, 'image/jpeg').arrayBuffer())
  assert.deepEqual([...display], [255, 216, 255, 218, 0, 2, 11, 12, 255, 217])
  assert.deepEqual(jpeg, original)
  // A PNG chunk fixture, not an actual decodable image. Pixel decode remains a browser acceptance item.
  const pngChunk = (type, payload) => {
    const bytes = new Uint8Array(12 + payload.length)
    new DataView(bytes.buffer).setUint32(0, payload.length)
    bytes.set(Buffer.from(type), 4); bytes.set(payload, 8)
    return bytes
  }
  const signature = new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10])
  const idat = pngChunk('IDAT', new Uint8Array([1, 2, 3]))
  const exif = pngChunk('eXIf', new Uint8Array([4, 5]))
  const end = pngChunk('IEND', new Uint8Array())
  const raw = Buffer.concat([signature, exif, idat, end])
  const before = new Uint8Array(raw)
  assert.deepEqual(new Uint8Array(await researchRasterBlob(raw, 'image/png').arrayBuffer()), new Uint8Array(Buffer.concat([signature, idat, end])))
  assert.deepEqual(new Uint8Array(raw), before)
})

test('binary decoder rejects nonbinary, colored, transparent, wrong-sized masks', () => {
  const decoded = decodeBinaryMask(binaryRgba([1, 0, 0, 0, 1, 1]), 3, 2)
  assert.deepEqual([...decoded.mask], [1, 0, 0, 0, 1, 1])
  assert.deepEqual([decoded.foregroundPixels, decoded.widthPx, decoded.heightPx], [3, 3, 2])
  for (const [index, value] of [[0, 128], [1, 0], [3, 0]]) {
    const rgba = binaryRgba([1, 0, 0, 0, 1, 1]); rgba[index] = value
    assert.throws(() => decodeBinaryMask(rgba, 3, 2), /0\/255/)
  }
  assert.throws(() => decodeBinaryMask(new Uint8Array(4), 3, 2), /尺寸/)
  assert.throws(() => assertMaskMeasurements(decoded, fixture().measurements), /像素数/)
})

test('empty mask remains transparent overlay and zero foreground, not a missing artifact', () => {
  const original = new Uint8ClampedArray([10, 20, 30, 255, 90, 80, 70, 255, 40, 50, 60, 255, 5, 6, 7, 255, 0, 0, 0, 0, 255, 255, 255, 255])
  const decoded = decodeBinaryMask(binaryRgba([0, 0, 0, 0, 0, 0]), 3, 2)
  assert.equal(decoded.foregroundPixels, 0)
  assert.equal(decoded.widthPx, 0)
  assert.deepEqual(renderResearchRaster(original, decoded.mask, 'overlay'), original)
  assert.deepEqual(renderResearchRaster(original, decoded.mask, 'original'), original)
  assert.deepEqual(renderResearchRaster(original, decoded.mask, 'mask'), binaryRgba([0, 0, 0, 0, 0, 0]))
  assertMaskMeasurements(decoded, { foregroundPixels: 0, foregroundAreaPx2: 0, widthPx: null, heightPx: null })
  assert.throws(() => assertMaskMeasurements(decoded, null), /不一致/)
})

test('overlay changes only actual foreground at unchanged non-square raster indices', () => {
  const original = new Uint8ClampedArray(24).fill(100)
  for (let index = 3; index < original.length; index += 4) original[index] = 255
  const mask = new Uint8Array([1, 0, 0, 0, 0, 1])
  const overlay = renderResearchRaster(original, mask, 'overlay')
  for (let index = 0; index < 6; index += 1) {
    const pixel = [...overlay.slice(index * 4, index * 4 + 4)]
    assert.deepEqual(pixel, mask[index] ? [162, 60, 60, 255] : [100, 100, 100, 255])
  }
  assert.deepEqual(renderResearchRaster(original, mask, 'mask'), binaryRgba([...mask]))
})

test('PNG header verifies H/W orientation and rejects non-PNG or mismatched geometry', () => {
  const bytes = new Uint8Array(33)
  bytes.set([137, 80, 78, 71, 13, 10, 26, 10], 0)
  bytes.set(Buffer.from('IHDR'), 12)
  const view = new DataView(bytes.buffer); view.setUint32(16, 3); view.setUint32(20, 2)
  assertMaskPngHeader(bytes, 3, 2)
  assert.throws(() => assertMaskPngHeader(bytes, 2, 3), /W\/H/)
  bytes[0] = 0
  assert.throws(() => assertMaskPngHeader(bytes, 3, 2), /PNG/)
})

test('coordinates honor actual image rect offsets and 50/100/200% scaling, no transpose', () => {
  for (const zoom of [0.5, 1, 2]) {
    const rect = { left: 57, top: 83, width: 30 * zoom, height: 20 * zoom }
    assert.deepEqual(originalPixelAt(57, 83, rect, 30, 20), { y: 0, x: 0 })
    assert.deepEqual(originalPixelAt(57 + 29.5 * zoom, 83 + 19.5 * zoom, rect, 30, 20), { y: 19, x: 29 })
    assert.equal(originalPixelAt(57 + rect.width, 83, rect, 30, 20), null)
    assert.equal(originalPixelAt(56, 83, rect, 30, 20), null)
  }
})

// Fetch tests do not start HTTP, log tokens, exercise server authorization or claim D-matrix passage.
test('POST sends exactly raw imageDataUrl with JWT/no-store/omit and never an owner or patient', async () => {
  const calls = []
  const api = transport(async (...args) => { calls.push(args); return json(fixture()) })
  await api.segment(imageDataUrl)
  assert.equal(calls.length, 1)
  const [url, options] = calls[0]
  assert.equal(url, 'https://unit.invalid/metric/research/segment')
  assert.deepEqual(JSON.parse(options.body), { imageDataUrl })
  assert.equal(options.headers.Authorization, 'Bearer unit-token')
  assert.equal(options.cache, 'no-store')
  assert.equal(options.credentials, 'omit')
  assert.equal(options.redirect, 'error')
})

test('each request reads current token; binary artifacts are fetched with JWT, never image endpoint src', async () => {
  let token = 'unit-token-a'
  const headers = []
  const api = transport(async (_url, options) => {
    headers.push(options.headers.Authorization)
    return new Response(new Uint8Array([1, 2, 3]), { headers: { 'Content-Type': 'image/png' } })
  }, { getToken: () => token })
  assert.ok(await api.getArtifact(ORIGINAL) instanceof Blob)
  token = 'unit-token-b'
  await api.getArtifact(MASK)
  assert.deepEqual(headers, ['Bearer unit-token-a', 'Bearer unit-token-b'])
})

test('no token means no network request', async () => {
  let calls = 0
  const api = transport(async () => { calls += 1 }, { getToken: () => null })
  await assert.rejects(api.getResults(), (error) => error.status === 401 && error.code === 'UNAUTHORIZED')
  assert.equal(calls, 0)
})

test('HTTP failure keeps exact status/code/payload.result, with zero retries or fallback', async () => {
  for (const status of [401, 403, 404, 502, 503]) {
    let calls = 0
    const payload = { code: `UNIT_${status}`, message: 'Synthetic rejection', result: failedFixture() }
    const api = transport(async () => { calls += 1; return json(payload, status) })
    await assert.rejects(api.segment(imageDataUrl), (error) => {
      assert.ok(error instanceof ResearchApiError)
      assert.equal(error.status, status)
      assert.equal(error.code, payload.code)
      assert.deepEqual(error.result, payload.result)
      assert.deepEqual(error.payload, payload)
      return true
    })
    assert.equal(calls, 1)
  }
})

test('ambiguous POST network failure and malformed 200 JSON are not retried', async () => {
  for (const failure of ['network', 'bad-json']) {
    let calls = 0
    const api = transport(async () => {
      calls += 1
      if (failure === 'network') throw new TypeError('synthetic connection loss')
      return new Response('invalid json', { status: 200 })
    })
    await assert.rejects(api.segment(imageDataUrl), (error) => {
      assert.equal(error.ambiguous, true)
      assert.equal(error.status, failure === 'network' ? null : 200)
      assert.match(error.message, /刷新科研历史/)
      return true
    })
    assert.equal(calls, 1)
  }
})

test('bad list shape/JSON/nullable contract is an error, never [] or fabricated success', async () => {
  for (const response of [json({ results: [] }), new Response('bad json'), json([{}]), json([fixture(), fixture()])]) {
    await assert.rejects(transport(async () => response).getResults(), ResearchApiError)
  }
  const failed = failedFixture(); failed.id = '10000000-0000-4000-8000-000000000002'
  const api = transport(async () => json([fixture(), failed]))
  assert.equal((await api.getResults()).length, 2)
  const value = fixture(); delete value.measurements.confidence
  await assert.rejects(transport(async () => json(value)).segment(imageDataUrl), (error) => error.code === 'RESEARCH_CONTRACT_MISMATCH' && error.status === 200)
})

test('GET result id mismatch rejected; association sends explicit null and requires response match', async () => {
  const other = '10000000-0000-4000-8000-000000000002'
  await assert.rejects(transport(async () => json(fixture())).getResult(other), /requested result id/)
  let body
  const api = transport(async (_url, options) => { body = JSON.parse(options.body); return json(fixture()) })
  await api.associate(ID, null)
  assert.deepEqual(body, { patientId: null })
  await assert.rejects(api.associate(ID, PATIENT), /association result/)
})

test('delete requires 204 and uses no repeated request after ambiguity', async () => {
  let calls = 0
  const api = transport(async () => { calls += 1; return new Response(null, { status: 204 }) })
  await api.deleteResult(ID)
  assert.equal(calls, 1)
  await assert.rejects(transport(async () => json({})).deleteResult(ID), (error) => error.ambiguous && error.status === 200)
})

test('auth change aborts in-flight request; ignored abort/late response cannot return another session data', async () => {
  let session = 'test-session'
  let listener
  let resolveResponse
  let signal
  let unsubscribed = false
  const api = transport((_url, options) => {
    signal = options.signal
    return new Promise((resolve) => { resolveResponse = resolve })
  }, {
    getSession: () => session,
    subscribeAuth: (callback) => { listener = callback; return () => { unsubscribed = true } },
  })
  const promise = api.getResults()
  session = 'different-user-or-token'
  listener()
  assert.equal(signal.aborted, true)
  resolveResponse(json([fixture()]))
  await assert.rejects(promise, { name: 'AbortError' })
  assert.equal(unsubscribed, true)
})

test('caller abort and session mismatch before request prevent stale reads or writes', async () => {
  let calls = 0
  const api = transport(async () => { calls += 1; return json([]) })
  const controller = new AbortController(); controller.abort()
  await assert.rejects(api.getResults({ signal: controller.signal }), { name: 'AbortError' })
  const stale = transport(async () => { calls += 1 }, { getSession: () => 'new-session' })
  await assert.rejects(stale.segment(imageDataUrl), { name: 'AbortError' })
  assert.equal(calls, 0)
})
