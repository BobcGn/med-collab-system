export class ResearchIntegrityError extends Error {
  constructor(message) {
    super(message)
    this.name = 'ResearchIntegrityError'
    this.code = 'ARTIFACT_INTEGRITY_ERROR'
  }
}

export async function researchSha256(bytes, subtle = globalThis.crypto?.subtle) {
  if (!subtle?.digest) {
    throw new ResearchIntegrityError('Web Crypto 不可用，无法核验工件完整性；不显示未经核验的像素。请使用受信任的 HTTPS 或 localhost 环境。')
  }
  const digest = await subtle.digest('SHA-256', bytes)
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, '0')).join('')
}

export async function verifyResearchBlob(blob, artifact) {
  if (blob.size !== artifact.bytes || blob.type.split(';')[0].trim() !== artifact.mimeType) {
    throw new ResearchIntegrityError('工件字节数或 MIME 与当前记录不一致。')
  }
  const bytes = new Uint8Array(await blob.arrayBuffer())
  const sha256 = await researchSha256(bytes)
  if (sha256 !== artifact.sha256.toLowerCase()) {
    throw new ResearchIntegrityError('工件下载字节 SHA-256 校验失败。')
  }
  return { bytes, sha256 }
}

// Decode a metadata-only memory copy in encoded raster order. ImageIO/Pillow do not
// auto-rotate this research input; browser EXIF auto-orientation must not move pixels.
// No compressed pixel payload is changed, resampled or uploaded from this copy.
export function researchRasterBlob(bytes, mimeType) {
  const parts = []
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  let keptFrom = 0
  if (mimeType === 'image/jpeg' && bytes[0] === 255 && bytes[1] === 216) {
    let offset = 2
    while (offset + 3 < bytes.length) {
      const markerStart = offset
      if (bytes[offset] !== 255) throw new ResearchIntegrityError('JPEG 标记结构无效。')
      while (bytes[offset] === 255) offset += 1
      const marker = bytes[offset++]
      if (marker === 218 || marker === 217) break // Preserve all entropy-coded data after SOS.
      if (marker === 1 || (marker >= 208 && marker <= 215)) continue
      if (offset + 2 > bytes.length) throw new ResearchIntegrityError('JPEG 元数据截断。')
      const length = view.getUint16(offset)
      const end = offset + length
      if (length < 2 || end > bytes.length) throw new ResearchIntegrityError('JPEG 元数据尺寸无效。')
      if (marker === 225 && length >= 8 && String.fromCharCode(...bytes.subarray(offset + 2, offset + 8)) === 'Exif\u0000\u0000') {
        parts.push(bytes.subarray(keptFrom, markerStart))
        keptFrom = end
      }
      offset = end
    }
  } else if (mimeType === 'image/png' && bytes[0] === 137 && bytes[1] === 80) {
    let offset = 8
    while (offset + 12 <= bytes.length) {
      const end = offset + view.getUint32(offset) + 12
      if (end > bytes.length) throw new ResearchIntegrityError('PNG 工件块尺寸无效。')
      if (String.fromCharCode(...bytes.subarray(offset + 4, offset + 8)) === 'eXIf') {
        parts.push(bytes.subarray(keptFrom, offset))
        keptFrom = end
      }
      offset = end
    }
  }
  parts.push(bytes.subarray(keptFrom))
  return new Blob(parts, { type: mimeType })
}

export function assertMaskPngHeader(bytes, width, height) {
  const signature = [137, 80, 78, 71, 13, 10, 26, 10]
  if (bytes.length < 33 || signature.some((byte, index) => byte !== bytes[index])
    || String.fromCharCode(...bytes.slice(12, 16)) !== 'IHDR') {
    throw new ResearchIntegrityError('mask 工件不是有效 PNG。')
  }
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  if (view.getUint32(16) !== width || view.getUint32(20) !== height) {
    throw new ResearchIntegrityError('mask PNG 尺寸与原图 W/H 不一致。')
  }
}

export function decodeBinaryMask(rgba, width, height) {
  if (rgba.length !== width * height * 4) throw new ResearchIntegrityError('mask 像素缓冲区尺寸不一致。')
  const mask = new Uint8Array(width * height)
  let foregroundPixels = 0
  let minX = width; let minY = height; let maxX = -1; let maxY = -1
  for (let index = 0; index < mask.length; index += 1) {
    const offset = index * 4
    const value = rgba[offset]
    if ((value !== 0 && value !== 255) || rgba[offset + 1] !== value || rgba[offset + 2] !== value || rgba[offset + 3] !== 255) {
      throw new ResearchIntegrityError('mask 必须是完全不透明、仅含 0/255 的二值 PNG；已拒绝叠加。')
    }
    if (value === 255) {
      mask[index] = 1
      foregroundPixels += 1
      const x = index % width
      const y = Math.floor(index / width)
      minX = Math.min(minX, x); maxX = Math.max(maxX, x)
      minY = Math.min(minY, y); maxY = Math.max(maxY, y)
    }
  }
  return {
    mask, foregroundPixels,
    widthPx: foregroundPixels === 0 ? 0 : maxX - minX + 1,
    heightPx: foregroundPixels === 0 ? 0 : maxY - minY + 1,
  }
}

export async function canonicalMaskSha256(mask, width, height, subtle = globalThis.crypto?.subtle) {
  if (mask.length !== width * height || mask.some((value) => value !== 0 && value !== 1)) {
    throw new ResearchIntegrityError('canonical mask 必须为原图尺寸的 C-order uint8 0/1 数组。')
  }
  const prefix = new TextEncoder().encode(`mask-u8-v1:${height}:${width}:`)
  const bytes = new Uint8Array(prefix.length + mask.length)
  bytes.set(prefix)
  bytes.set(mask, prefix.length)
  return researchSha256(bytes, subtle)
}

export function assertMaskMeasurements(decoded, measurements) {
  if (measurements === null || decoded.foregroundPixels !== measurements.foregroundPixels
    || decoded.foregroundPixels !== measurements.foregroundAreaPx2
    || (measurements.widthPx !== null && decoded.widthPx !== measurements.widthPx)
    || (measurements.heightPx !== null && decoded.heightPx !== measurements.heightPx)) {
    throw new ResearchIntegrityError('真实 mask 前景像素数/像素范围与当前记录测量不一致；已拒绝叠加。')
  }
}

// Rendering only, not medical inference. Mask C-order indices are never transformed.
export function renderResearchRaster(original, mask, mode) {
  if (original.length !== mask.length * 4 || !['original', 'mask', 'overlay'].includes(mode)) {
    throw new ResearchIntegrityError('显示缓冲区与 mask 尺寸或视图模式不一致。')
  }
  const rgba = new Uint8ClampedArray(original)
  for (let index = 0; index < mask.length; index += 1) {
    const offset = index * 4
    if (mode === 'mask') {
      rgba[offset] = rgba[offset + 1] = rgba[offset + 2] = mask[index] * 255
      rgba[offset + 3] = 255
    } else if (mode === 'overlay' && mask[index] === 1) {
      const alpha = 0.4
      const backgroundAlpha = original[offset + 3] / 255
      const combinedAlpha = alpha + backgroundAlpha * (1 - alpha)
      rgba[offset] = Math.round((255 * alpha + original[offset] * backgroundAlpha * (1 - alpha)) / combinedAlpha)
      rgba[offset + 1] = Math.round(original[offset + 1] * backgroundAlpha * (1 - alpha) / combinedAlpha)
      rgba[offset + 2] = Math.round(original[offset + 2] * backgroundAlpha * (1 - alpha) / combinedAlpha)
      rgba[offset + 3] = Math.round(combinedAlpha * 255)
    }
  }
  return rgba
}

export function originalPixelAt(clientX, clientY, rect, width, height) {
  if (rect.width <= 0 || rect.height <= 0) return null
  const x = Math.floor((clientX - rect.left) * width / rect.width)
  const y = Math.floor((clientY - rect.top) * height / rect.height)
  return x >= 0 && x < width && y >= 0 && y < height ? { y, x } : null
}
