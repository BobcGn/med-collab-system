import { useEffect, useRef, useState } from 'react'
import { authStore } from '../lib/auth.js'
import { createResearchApi, getResearchSessionKey } from '../lib/researchApi.js'
import {
  assertMaskMeasurements,
  assertMaskPngHeader,
  canonicalMaskSha256,
  decodeBinaryMask,
  originalPixelAt,
  renderResearchRaster,
  researchRasterBlob,
  ResearchIntegrityError,
  verifyResearchBlob,
} from '../lib/researchPixels.js'

function readImagePixels(blob, width, height, signal, urls) {
  const url = URL.createObjectURL(blob)
  urls.add(url)
  const image = new Image()
  return new Promise((resolve, reject) => {
    const abort = () => reject(new DOMException('工件读取已取消。', 'AbortError'))
    signal.addEventListener('abort', abort, { once: true })
    const finish = (callback, value) => {
      signal.removeEventListener('abort', abort)
      callback(value)
    }
    image.onload = () => {
      const canvas = document.createElement('canvas')
      try {
        if (signal.aborted) throw new DOMException('工件读取已取消。', 'AbortError')
        if (image.naturalWidth !== width || image.naturalHeight !== height) {
          throw new ResearchIntegrityError('解码图像的原始 W/H 与当前记录不一致。')
        }
        canvas.width = width
        canvas.height = height
        const context = canvas.getContext('2d', { willReadFrequently: true })
        if (!context) throw new ResearchIntegrityError('当前浏览器无法读取 canvas 像素。')
        context.imageSmoothingEnabled = false
        context.drawImage(image, 0, 0)
        finish(resolve, context.getImageData(0, 0, width, height).data)
      } catch (error) {
        finish(reject, error)
      } finally {
        canvas.width = 0
        canvas.height = 0
      }
    }
    image.onerror = () => finish(reject, new ResearchIntegrityError('工件图像解码失败。'))
    if (signal.aborted) finish(reject, new DOMException('工件读取已取消。', 'AbortError'))
    else image.src = url
  }).finally(() => {
    image.onload = null
    image.onerror = null
    image.src = ''
    URL.revokeObjectURL(url)
    urls.delete(url)
  })
}

const errorText = (error) => `${error.status === undefined || error.status === null ? '' : `HTTP ${error.status} · `}${error.code || 'ARTIFACT_INTEGRITY_ERROR'}：${error.message}`
const initialData = (record) => ({ record, original: null, decoded: null, hashes: null, loading: true, originalError: '', maskError: '' })

export default function ResearchMaskViewer({ result, sessionKey }) {
  const [data, setData] = useState(() => initialData(result))
  const [mode, setMode] = useState('overlay')
  const [zoom, setZoom] = useState(1)
  const [cursor, setCursor] = useState(null)
  const [renderError, setRenderError] = useState('')
  const originalCanvas = useRef(null)
  const predictionCanvas = useRef(null)
  const originalViewport = useRef(null)
  const predictionViewport = useRef(null)

  useEffect(() => {
    const controller = new AbortController()
    const urls = new Set()
    const api = createResearchApi({ sessionKey })
    const current = () => !controller.signal.aborted && getResearchSessionKey() === sessionKey
    const guard = () => { if (!current()) throw new DOMException('登录状态已改变。', 'AbortError') }
    const clearPixels = () => {
      for (const canvas of [originalCanvas.current, predictionCanvas.current]) {
        if (canvas) { canvas.width = 0; canvas.height = 0 }
      }
      urls.forEach((url) => URL.revokeObjectURL(url))
      urls.clear()
    }
    const unsubscribe = authStore.subscribe(() => {
      if (getResearchSessionKey() !== sessionKey) {
        controller.abort()
        clearPixels()
        setData(initialData(null))
        setCursor(null)
        setRenderError('')
      }
    })
    setData(initialData(result))
    setCursor(null)
    setRenderError('')
    setMode('overlay')
    setZoom(1)

    const load = async () => {
      const original = result.artifacts.find((artifact) => artifact.kind === 'original')
      const mask = result.artifacts.find((artifact) => artifact.kind === 'mask')
      const missingMask = `无mask工件${result.error ? `；模型/服务错误：${result.error.code}` : '；不是空预测'}。`
      if (!mask && current()) setData((previous) => ({ ...previous, maskError: missingMask }))
      let originalPixels
      let originalHash
      try {
        guard()
        if (!original) throw new ResearchIntegrityError('无原图工件，无法核验原图坐标。')
        const blob = await api.getArtifact(original.id, { signal: controller.signal })
        const verified = await verifyResearchBlob(blob, original)
        guard()
        originalPixels = await readImagePixels(researchRasterBlob(verified.bytes, original.mimeType), result.originalWidth, result.originalHeight, controller.signal, urls)
        guard()
        originalHash = verified.sha256
        setData((previous) => ({ ...previous, original: originalPixels, hashes: { originalSha256: originalHash } }))
      } catch (error) {
        if (!current() || error.name === 'AbortError') return
        setData((previous) => ({ ...previous, loading: false, originalError: errorText(error), maskError: mask ? '未核验原图，不显示 mask 或叠加。' : missingMask }))
        return
      }
      try {
        if (!mask) {
          throw new ResearchIntegrityError(missingMask)
        }
        if (mask.rasterSha256 === null) throw new ResearchIntegrityError('mask 缺少 canonical 栅格 SHA-256，无法核验。')
        const blob = await api.getArtifact(mask.id, { signal: controller.signal })
        const verified = await verifyResearchBlob(blob, mask)
        guard()
        assertMaskPngHeader(verified.bytes, result.originalWidth, result.originalHeight)
        const rgba = await readImagePixels(researchRasterBlob(verified.bytes, mask.mimeType), result.originalWidth, result.originalHeight, controller.signal, urls)
        guard()
        const decoded = decodeBinaryMask(rgba, result.originalWidth, result.originalHeight)
        const rasterSha256 = await canonicalMaskSha256(decoded.mask, result.originalWidth, result.originalHeight)
        guard()
        if (rasterSha256 !== mask.rasterSha256.toLowerCase()) throw new ResearchIntegrityError('mask canonical 栅格 SHA-256 校验失败。')
        assertMaskMeasurements(decoded, result.measurements)
        setData((previous) => ({
          ...previous, decoded, loading: false,
          hashes: { originalSha256: originalHash, maskPngSha256: verified.sha256, maskRasterSha256: rasterSha256 },
        }))
      } catch (error) {
        if (!current() || error.name === 'AbortError') return
        setData((previous) => ({ ...previous, decoded: null, loading: false, maskError: errorText(error) }))
      }
    }
    load()
    return () => {
      unsubscribe()
      controller.abort()
      clearPixels()
    }
  }, [result, sessionKey])

  const visible = data.record === result && getResearchSessionKey() === sessionKey ? data : initialData(null)
  useEffect(() => {
    const draw = (canvas, rgba) => {
      if (!canvas) return
      if (!rgba) { canvas.width = 0; canvas.height = 0; return }
      canvas.width = result.originalWidth
      canvas.height = result.originalHeight
      const context = canvas.getContext('2d')
      if (!context) throw new ResearchIntegrityError('当前浏览器无法创建显示 canvas；未展示像素。')
      context.imageSmoothingEnabled = false
      context.putImageData(new ImageData(new Uint8ClampedArray(rgba), result.originalWidth, result.originalHeight), 0, 0)
    }
    try {
      draw(originalCanvas.current, visible.original)
      draw(predictionCanvas.current, visible.original && (mode === 'original' || visible.decoded)
        ? mode === 'original' ? visible.original : renderResearchRaster(visible.original, visible.decoded.mask, mode)
        : null)
    } catch (error) {
      for (const canvas of [originalCanvas.current, predictionCanvas.current]) {
        if (canvas) { canvas.width = 0; canvas.height = 0 }
      }
      setRenderError(errorText(error))
    }
  }, [visible.original, visible.decoded, result.originalWidth, result.originalHeight, mode])

  useEffect(() => {
    if (originalViewport.current && predictionViewport.current) {
      predictionViewport.current.scrollLeft = originalViewport.current.scrollLeft
      predictionViewport.current.scrollTop = originalViewport.current.scrollTop
    }
  }, [visible.decoded, mode, zoom])

  const syncScroll = (event, target) => {
    if (!target.current) return
    if (target.current.scrollLeft !== event.currentTarget.scrollLeft) target.current.scrollLeft = event.currentTarget.scrollLeft
    if (target.current.scrollTop !== event.currentTarget.scrollTop) target.current.scrollTop = event.currentTarget.scrollTop
  }
  const locate = (event) => setCursor(originalPixelAt(
    event.clientX, event.clientY, event.currentTarget.getBoundingClientRect(), result.originalWidth, result.originalHeight,
  ))
  const canvasStyle = { width: result.originalWidth * zoom, height: result.originalHeight * zoom }
  const canShowPrediction = !renderError && visible.original && (mode === 'original' || visible.decoded)

  return (
    <section className="rs-card" aria-labelledby="rs-viewer-heading">
      <div className="rs-row">
        <div>
          <h2 id="rs-viewer-heading">原图与真实分割工件</h2>
          <p className="rs-muted">原始缓冲区 {result.originalWidth} × {result.originalHeight} px · 左上原点 (0,0) · 数组 [y,x]</p>
        </div>
        <div className="rs-controls">
          <div className="rs-segmented" aria-label="预测视图">
            {[['original', '原图'], ['mask', 'mask'], ['overlay', '叠加']].map(([value, label]) => (
              <button key={value} type="button" aria-pressed={mode === value} onClick={() => setMode(value)}>{label}</button>
            ))}
          </div>
          <label className="rs-zoom">缩放
            <select value={zoom} onChange={(event) => { setZoom(parseFloat(event.target.value)); setCursor(null) }}>
              <option value="0.5">50%</option><option value="1">100%</option><option value="2">200%</option>
            </select>
          </label>
        </div>
      </div>
      <div className="rs-viewer-grid">
        <div className="rs-raster-pane">
          <h3>原始上传图</h3>
          <div className="rs-raster-viewport" ref={originalViewport} onScroll={(event) => syncScroll(event, predictionViewport)}>
            {visible.original && !renderError ? <div className="rs-raster-stage"><canvas ref={originalCanvas} width={result.originalWidth} height={result.originalHeight} style={canvasStyle} onPointerMove={locate} onPointerLeave={() => setCursor(null)} aria-label="经字节哈希核验的原始尺寸图像" /></div>
              : <p className="rs-viewer-placeholder">{visible.originalError || renderError ? '原图不可用' : '正在读取并核验原图…'}</p>}
          </div>
        </div>
        <div className="rs-raster-pane">
          <h3>{mode === 'overlay' ? '真实 mask 像素叠加' : mode === 'mask' ? '真实二值 mask' : '原图（同一坐标）'}</h3>
          <div className="rs-raster-viewport" ref={predictionViewport} onScroll={(event) => syncScroll(event, originalViewport)}>
            {canShowPrediction ? <div className="rs-raster-stage"><canvas ref={predictionCanvas} width={result.originalWidth} height={result.originalHeight} style={canvasStyle} onPointerMove={locate} onPointerLeave={() => setCursor(null)} aria-label={mode === 'mask' ? '经字节及canonical哈希核验的真实二值mask' : '原图坐标像素视图'} /></div>
              : <p className="rs-viewer-placeholder">{visible.maskError || renderError ? '无可展示的已核验 mask' : '正在下载并核验 mask…'}<br />不使用 overlay 工件、SVG 或边界框替代。</p>}
          </div>
        </div>
      </div>
      <p className="rs-coordinate">原图坐标 [y,x]：{cursor ? `[${cursor.y}, ${cursor.x}]${visible.decoded ? ` · mask=${visible.decoded.mask[cursor.y * result.originalWidth + cursor.x]}` : ''}` : '—'} · nearest / imageSmoothingEnabled=false · 两侧同步滚动</p>
      {visible.loading ? <p className="rs-muted" role="status">正在进行工件完整性核验；此过程不是模型或医学验收。</p> : null}
      {visible.originalError ? <p className="rs-error" role="alert">{visible.originalError}</p> : null}
      {visible.maskError ? <p className="rs-error" role="alert">{visible.maskError}</p> : null}
      {renderError ? <p className="rs-error" role="alert">{renderError}</p> : null}
      {visible.decoded && !renderError ? <div className={visible.decoded.foregroundPixels === 0 ? 'rs-warning' : 'rs-verified'} role="status">
        {visible.decoded.foregroundPixels === 0
          ? '空预测/未检出前景，需复核，并非正常 · 0 pixels'
          : `工件完整性已核验 · ${visible.decoded.foregroundPixels} 前景 pixels（不是医学有效性验证）`}
      </div> : null}
      {visible.hashes ? <details className="rs-details">
        <summary>实际计算的工件 SHA-256{visible.decoded ? '（字节与 canonical 栅格匹配）' : '（仅原图）'}</summary>
        <pre>{JSON.stringify(visible.hashes, null, 2)}</pre>
      </details> : null}
      <p className="rs-muted">mask 仅以原图尺寸 0/1 栅格显示；叠加红色仅来自真实前景像素。全 0 PNG 与缺失/损坏工件分别处理，不补轮廓、不生成 Dice。</p>
    </section>
  )
}
