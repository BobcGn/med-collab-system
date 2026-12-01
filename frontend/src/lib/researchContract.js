// Research-only contract checks. Never coerce nulls or manufacture model/measurement values.
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const SHA256 = /^[0-9a-f]{64}$/i
const STATUSES = ['pending', 'completed', 'limited', 'failed']
export const MAX_RESEARCH_UPLOAD_BYTES = 10 * 1024 * 1024

export class ResearchContractError extends Error {
  constructor(field) {
    super(`科研响应不完整或不符合契约：${field}`)
    this.name = 'ResearchContractError'
    this.code = 'RESEARCH_CONTRACT_MISMATCH'
  }
}

const requireValue = (condition, field) => {
  if (!condition) throw new ResearchContractError(field)
}
const object = (value) => value !== null && typeof value === 'object' && !Array.isArray(value)
const text = (value) => typeof value === 'string' && value.length > 0
const integer = (value) => Number.isSafeInteger(value) && value >= 0
const nullableId = (value) => value === null || (typeof value === 'string' && UUID.test(value))
const hash = (value) => typeof value === 'string' && SHA256.test(value)
const timestamp = (value) => text(value) && Number.isFinite(Date.parse(value))

export function assertResearchId(value) {
  requireValue(typeof value === 'string' && UUID.test(value), 'id')
  return value
}

function assertSafeSource(value) {
  if (Array.isArray(value)) {
    value.forEach(assertSafeSource)
  } else if (object(value)) {
    for (const [key, child] of Object.entries(value)) {
      requireValue(!/base64|(?:^|_)path$/i.test(key), 'source 包含禁止的工件内容/路径')
      assertSafeSource(child)
    }
  } else if (typeof value === 'string') {
    requireValue(!/^data:/i.test(value), 'source 包含内联影像')
  }
}

function assertModel(model) {
  requireValue(object(model), 'model')
  const expected = {
    architectureId: 'moe_unet_soft_v1', routingMode: 'dynamic_soft', experiment: 'E3',
    seed: 42, checkpointEpoch: 29, device: 'mps', dtype: 'float32',
    inferenceBatchSize: 2, singleImagePolicy: 'duplicate_single_return_first',
    intendedUse: 'research', minRegionPixels: 64,
    checkpointSha256: 'e25d0e0ebd3d255dc4f95b4fc74d15ebfe58332fe833a1654f5727992dc3eecd',
    trainingSourceSha256: '9ab10530d4816d26f25ec3540bd8ae54969163750fc3ae02551cbb78de5482c7',
    trainingManifestSha256: '358a8a8bd19404fa1f4aca24fa9b2e95394a83e5d1cbc3e9306fa8ed503177b0',
    bundleManifestSha256: '1d6e1fed9338eb1735fe3a442b1626f7fc0f7a9b06048caf53815f2eadc37669',
  }
  for (const [key, value] of Object.entries(expected)) {
    requireValue(model[key] === value, `model.${key}`)
  }
  requireValue(hash(model.bundleManifestSha256), 'model.bundleManifestSha256')
}

export function assertResearchResult(result) {
  requireValue(object(result), 'result')
  assertResearchId(result.id)
  requireValue(STATUSES.includes(result.status), 'status')
  requireValue(timestamp(result.createdAt) && timestamp(result.updatedAt), 'createdAt/updatedAt')
  requireValue(integer(result.originalWidth) && result.originalWidth > 0, 'originalWidth')
  requireValue(integer(result.originalHeight) && result.originalHeight > 0, 'originalHeight')
  requireValue(Number.isSafeInteger(result.originalWidth * result.originalHeight), 'original geometry')
  requireValue(hash(result.sourceImageSha256), 'sourceImageSha256')
  requireValue(result.intendedUse === 'research' && result.imageType === 'ULTRASOUND', 'intendedUse/imageType')
  requireValue(result.geometryUnit === 'px' && result.areaUnit === 'px²', 'geometryUnit/areaUnit')
  requireValue(nullableId(result.patientId), 'patientId (required nullable)')

  requireValue(Array.isArray(result.artifacts), 'artifacts')
  const kinds = new Set()
  const ids = new Set()
  for (const artifact of result.artifacts) {
    requireValue(object(artifact), 'artifact')
    assertResearchId(artifact.id)
    requireValue(['original', 'mask', 'overlay'].includes(artifact.kind), 'artifact.kind')
    requireValue(!kinds.has(artifact.kind) && !ids.has(artifact.id), 'duplicate artifact')
    kinds.add(artifact.kind)
    ids.add(artifact.id)
    requireValue(hash(artifact.sha256) && integer(artifact.bytes) && artifact.bytes > 0, 'artifact.sha256/bytes')
    requireValue(artifact.rasterSha256 === null || hash(artifact.rasterSha256), 'artifact.rasterSha256 (required nullable)')
    requireValue(artifact.kind === 'original'
      ? ['image/png', 'image/jpeg'].includes(artifact.mimeType)
      : artifact.mimeType === 'image/png', 'artifact.mimeType')
    if (artifact.kind === 'original') {
      requireValue(artifact.sha256.toLowerCase() === result.sourceImageSha256.toLowerCase(), 'original/source SHA256')
    }
  }

  if (result.model !== null) assertModel(result.model)
  if (result.measurements !== null) {
    const m = result.measurements
    requireValue(object(m), 'measurements (required nullable)')
    requireValue(integer(m.foregroundPixels) && m.foregroundPixels <= result.originalWidth * result.originalHeight, 'measurements.foregroundPixels')
    requireValue(m.foregroundAreaPx2 === m.foregroundPixels, 'measurements.foregroundAreaPx2')
    requireValue(integer(m.widthPx) && integer(m.heightPx), 'measurements.widthPx/heightPx')
    requireValue(m.widthPx === null || m.widthPx <= result.originalWidth, 'measurements.widthPx')
    requireValue(m.heightPx === null || m.heightPx <= result.originalHeight, 'measurements.heightPx')
    requireValue(m.foregroundPixels === 0
      ? (m.widthPx === null || m.widthPx === 0) && (m.heightPx === null || m.heightPx === 0)
      : integer(m.widthPx) && m.widthPx > 0 && integer(m.heightPx) && m.heightPx > 0, 'measurements foreground extent')
    requireValue(m.foregroundPixels === 0
      ? m.meanForegroundProbability === null
      : typeof m.meanForegroundProbability === 'number' && Number.isFinite(m.meanForegroundProbability)
        && m.meanForegroundProbability >= 0 && m.meanForegroundProbability <= 1, 'measurements.meanForegroundProbability')
    requireValue(m.confidence === null && m.confidenceCalibrated === false, 'measurements.confidence/confidenceCalibrated')
    for (const key of ['estimatedSizeMm', 'pixelSpacingMm', 'physicalAreaMm2']) {
      requireValue(m[key] === null, `measurements.${key} (required null)`)
    }
  }
  if (result.qualityGate !== null) {
    requireValue(object(result.qualityGate) && ['PASS', 'LIMITED', 'FAIL'].includes(result.qualityGate.status)
      && typeof result.qualityGate.reason === 'string', 'qualityGate (required nullable)')
    const qualityStatus = { PASS: 'completed', LIMITED: 'limited', FAIL: 'failed' }
    requireValue(qualityStatus[result.qualityGate.status] === result.status, 'qualityGate/status')
    if (result.measurements?.foregroundPixels === 0) requireValue(result.qualityGate.status === 'FAIL', 'empty mask qualityGate')
  }
  if (result.error !== null) {
    requireValue(object(result.error) && text(result.error.code) && text(result.error.message), 'error (required nullable)')
    requireValue(result.status === 'failed', 'error/status')
  }
  if (result.source !== null) {
    requireValue(object(result.source) && result.model !== null, 'source (required nullable)')
    assertSafeSource(result.source)
    requireValue(result.source.input_sha256 === result.sourceImageSha256, 'source.input_sha256')
    requireValue(object(result.source.original_size)
      && result.source.original_size.width === result.originalWidth
      && result.source.original_size.height === result.originalHeight, 'source.original_size')
    const modelFields = {
      architectureId: 'architecture_id', routingMode: 'routing_mode', experiment: 'experiment',
      seed: 'seed', checkpointEpoch: 'checkpoint_epoch', checkpointSha256: 'checkpoint_sha256',
      trainingSourceSha256: 'training_source_sha256', trainingManifestSha256: 'training_manifest_sha256',
      bundleManifestSha256: 'bundle_manifest_sha256', device: 'device', dtype: 'dtype',
      inferenceBatchSize: 'inference_batch_size', singleImagePolicy: 'single_image_policy',
      intendedUse: 'intended_use', minRegionPixels: 'min_region_pixels',
    }
    requireValue(object(result.source.model), 'source.model')
    for (const [publicKey, sourceKey] of Object.entries(modelFields)) {
      requireValue(result.source.model[sourceKey] === result.model[publicKey], `source.model.${sourceKey}`)
    }
  }
  if (['completed', 'limited'].includes(result.status) || result.qualityGate !== null) {
    requireValue(result.model !== null && result.measurements !== null && result.source !== null && result.qualityGate !== null, 'completed research evidence')
  }
  requireValue(Array.isArray(result.associationEvents), 'associationEvents')
  for (const event of result.associationEvents) {
    requireValue(object(event), 'associationEvent')
    assertResearchId(event.id)
    requireValue(text(event.actorId) && nullableId(event.previousPatientId) && nullableId(event.patientId)
      && timestamp(event.createdAt), 'associationEvent fields')
  }
  // Return the actual snapshot, with every null and all precision intact.
  return result
}

export function assertResearchUploadResult(result, sourceSha256) {
  assertResearchResult(result)
  requireValue(hash(sourceSha256) && result.sourceImageSha256.toLowerCase() === sourceSha256.toLowerCase(), 'uploaded image/source SHA256')
  return result
}

const orderedJson = (value) => {
  if (Array.isArray(value)) return value.map(orderedJson)
  if (!object(value)) return value
  return Object.fromEntries(Object.keys(value).sort().map((key) => [key, orderedJson(value[key])]))
}
const sameJson = (left, right) => JSON.stringify(orderedJson(left)) === JSON.stringify(orderedJson(right))

export function assertResearchAssociationResult(previous, next, patientId) {
  assertResearchResult(next)
  requireValue(next.id === previous.id && next.patientId === patientId, 'association result identity')
  for (const key of [
    'status', 'createdAt', 'originalWidth', 'originalHeight', 'sourceImageSha256', 'artifacts',
    'model', 'measurements', 'qualityGate', 'source', 'error', 'intendedUse', 'imageType', 'geometryUnit', 'areaUnit',
  ]) requireValue(sameJson(previous[key], next[key]), `association changed immutable ${key}`)
  requireValue(next.associationEvents.length > previous.associationEvents.length, 'association audit missing')
  const last = next.associationEvents.at(-1)
  requireValue(last.previousPatientId === previous.patientId && last.patientId === patientId, 'association audit transition')
  requireValue(previous.associationEvents.every((event) => next.associationEvents.some((item) => sameJson(item, event))), 'association audit lost previous events')
  return next
}

export function assertResearchPatients(patients) {
  requireValue(Array.isArray(patients), 'test-patients array')
  const ids = new Set()
  for (const patient of patients) {
    requireValue(object(patient), 'test-patient')
    assertResearchId(patient.id)
    requireValue(!ids.has(patient.id) && text(patient.hospitalId) && text(patient.label), 'test-patient fields')
    ids.add(patient.id)
  }
  return patients
}

export function validateResearchFile(file) {
  if (!file || !['image/png', 'image/jpeg'].includes(file.type)) {
    throw new Error('请选择 PNG 或 JPEG 原始栅格图。')
  }
  if (!Number.isSafeInteger(file.size) || file.size <= 0 || file.size > MAX_RESEARCH_UPLOAD_BYTES) {
    throw new Error('图片必须非空且不超过 10 MB；客户端不会缩放或压缩。')
  }
}

export function assertResearchDataUrl(value) {
  if (typeof value !== 'string' || !/^data:image\/(png|jpeg);base64,[A-Za-z0-9+/]+={0,2}$/.test(value)) {
    throw new Error('影像必须为未经缩放或压缩的 PNG/JPEG Data URL。')
  }
  const base64 = value.slice(value.indexOf(',') + 1)
  const padding = base64.endsWith('==') ? 2 : base64.endsWith('=') ? 1 : 0
  if (base64.length % 4 !== 0 || base64.length / 4 * 3 - padding > MAX_RESEARCH_UPLOAD_BYTES) {
    throw new Error('图片编码无效或超过 10 MB。')
  }
  return value
}
