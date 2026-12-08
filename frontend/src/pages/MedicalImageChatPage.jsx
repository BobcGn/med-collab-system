import { useEffect, useRef, useState } from 'react'
import { App as AntApp, Button, Select } from 'antd'
import { metricApi } from '../lib/api'
import { authStore } from '../lib/auth'
import { connectMetricAiSocket } from '../lib/ws'
import { useRouter } from '../lib/routeContext'
import { buildRegionVisual } from '../lib/regionVisual'
import { MissingContextGuard } from '../components/MissingContextGuard'

export default function MedicalImageChatPage() {
  const { message: notifier, modal } = AntApp.useApp()
  const { goBack, location, navigate } = useRouter()
  const query = new URLSearchParams(location.search)
  const patientId = query.get('patientId') || ''
  const patientName = query.get('patientName') || ''
  const hasContext = Boolean(patientId || patientName)
  const [messages, setMessages] = useState([])
  const [inputMessage, setInputMessage] = useState('')
  const [loading, setLoading] = useState(false)
  const [imageType, setImageType] = useState('XRAY')
  const [socketStatus, setSocketStatus] = useState('connecting')
  const [confirmedResultMessageId, setConfirmedResultMessageId] = useState('')
  const [generatingReportMessageId, setGeneratingReportMessageId] = useState('')
  const [historyReady, setHistoryReady] = useState(false)
  const socketRef = useRef(null)
  const chatScrollRef = useRef(null)
  const uploadInputRef = useRef(null)
  const persistTimerRef = useRef(null)
  const suppressPersistenceRef = useRef(false)

  const currentUser = authStore.getCurrentUser()

  const createRequestId = () => `req-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`
  const getHospitalId = () => currentUser?.hospitalId || 'unknown-hospital'
  const getConversationId = () => patientId || patientName || 'unknown-patient'
  const buildImageMessageId = (requestId) => `img-${requestId}`
  const buildResultMessageId = (requestId) => `result-${requestId}`
  const estimateDataUrlBytes = (value) => {
    if (typeof value !== 'string' || !value.startsWith('data:')) {
      return 0
    }
    const payload = value.slice(value.indexOf(',') + 1)
    return Math.max(0, Math.floor(payload.length * 3 / 4))
  }
  const loadImageElement = (source) => new Promise((resolve, reject) => {
    const image = new Image()
    image.onload = () => resolve(image)
    image.onerror = () => reject(new Error('图片预览解码失败'))
    image.src = source
  })
  const createPersistableImagePreview = async (source) => {
    if (typeof source !== 'string' || !source.startsWith('data:')) {
      return source
    }

    const sourceBytes = estimateDataUrlBytes(source)
    if (sourceBytes > 0 && sourceBytes <= 360 * 1024) {
      return source
    }

    try {
      const image = await loadImageElement(source)
      const width = image.naturalWidth || image.width
      const height = image.naturalHeight || image.height
      if (!width || !height) {
        return source
      }

      const attempts = [
        { maxEdge: 960, mimeType: 'image/jpeg', quality: 0.82 },
        { maxEdge: 768, mimeType: 'image/jpeg', quality: 0.72 },
        { maxEdge: 512, mimeType: 'image/jpeg', quality: 0.6 },
      ]

      let bestPreview = source
      for (const attempt of attempts) {
        const scale = Math.min(1, attempt.maxEdge / Math.max(width, height))
        const canvas = document.createElement('canvas')
        canvas.width = Math.max(1, Math.round(width * scale))
        canvas.height = Math.max(1, Math.round(height * scale))
        const context = canvas.getContext('2d')
        if (!context) {
          continue
        }
        context.drawImage(image, 0, 0, canvas.width, canvas.height)
        const preview = canvas.toDataURL(attempt.mimeType, attempt.quality)
        if (preview.length < bestPreview.length) {
          bestPreview = preview
        }
        if (estimateDataUrlBytes(preview) <= 220 * 1024) {
          return preview
        }
      }

      return bestPreview
    } catch (_error) {
      return source
    }
  }
  const sanitizeMessageForPersistence = async (message) => {
    const next = { ...message }
    const persistedContent = typeof next.persistedContent === 'string' && next.persistedContent
      ? next.persistedContent
      : await createPersistableImagePreview(next.content)
    const sourceImagePreview = typeof next.sourceImagePreview === 'string' && next.sourceImagePreview
      ? next.sourceImagePreview
      : await createPersistableImagePreview(next.sourceImage)
    delete next.saving
    delete next.persistedContent
    delete next.sourceImagePreview

    if (next.type === 'image' && persistedContent) {
      next.content = persistedContent
    }

    if (next.type === 'ai_result' && sourceImagePreview) {
      next.sourceImage = sourceImagePreview
    }

    return next
  }

  const scrollToBottom = () => {
    window.setTimeout(() => {
      if (chatScrollRef.current) {
        chatScrollRef.current.scrollTop = chatScrollRef.current.scrollHeight
      }
    }, 80)
  }

  const persistConversation = async () => {
    if (!historyReady || suppressPersistenceRef.current) {
      return
    }

    const serializableMessages = await Promise.all(
      messages
        .filter((message) => !message.ephemeral)
        .map(sanitizeMessageForPersistence),
    )

    await metricApi.saveConversationHistory(getConversationId(), {
      conversationId: getConversationId(),
      patientName,
      hospitalId: getHospitalId(),
      confirmedResultMessageId: confirmedResultMessageId || null,
      messages: serializableMessages,
      updatedAt: new Date().toISOString(),
    })
  }

  useEffect(() => {
    scrollToBottom()
  }, [messages])

  useEffect(() => {
    if (!historyReady || suppressPersistenceRef.current) {
      return
    }

    if (persistTimerRef.current) {
      window.clearTimeout(persistTimerRef.current)
    }

    persistTimerRef.current = window.setTimeout(() => {
      persistConversation().catch((error) => {
        console.error('保存对话历史失败:', error)
        notifier.warning('对话历史自动保存失败，请检查网络后重试。')
      })
    }, 300)

    return () => {
      if (persistTimerRef.current) {
        window.clearTimeout(persistTimerRef.current)
      }
    }
  }, [messages, confirmedResultMessageId, historyReady])

  useEffect(() => {
    let active = true

    const normalizeConfidence = (value) => {
      if (typeof value !== 'number' || Number.isNaN(value) || value <= 0) {
        return null
      }
      const normalized = value <= 1 ? value * 100 : value
      return Math.round(normalized)
    }

    const isRecord = (value) => value != null && typeof value === 'object' && !Array.isArray(value)

    const formatValue = (value) => {
      if (typeof value === 'number') {
        return Number.isInteger(value) ? `${value}` : `${Number(value.toFixed(1))}`
      }
      if (Array.isArray(value)) {
        return value.map(formatValue).join('、')
      }
      return value == null ? '-' : `${value}`
    }

    const extractMetricIndicators = (metrics) => {
      if (!isRecord(metrics)) {
        return []
      }
      if (Array.isArray(metrics.metrics)) {
        return metrics.metrics.flatMap(extractMetricIndicators)
      }
      if (typeof metrics.name === 'string' && metrics.value != null) {
        return [{
          name: metrics.name,
          value: formatValue(metrics.value),
          unit: typeof metrics.unit === 'string' ? metrics.unit : '',
          interpretation: typeof metrics.referenceRange === 'string' ? metrics.referenceRange : '',
        }]
      }
      return Object.entries(metrics)
        .filter(([key, value]) => key !== 'kind' && key !== 'confidence' && value != null && value !== '')
        .map(([key, value]) => ({
          name: key,
          value: formatValue(value),
          unit: '',
          interpretation: '',
        }))
    }

    const normalizeTextList = (value) => Array.isArray(value)
      ? value.map((item) => (typeof item === 'string' ? item.trim() : '')).filter(Boolean)
      : []

    const normalizeIndicatorItems = (value) => Array.isArray(value)
      ? value.map((item) => {
        if (!isRecord(item) || typeof item.name !== 'string') {
          return null
        }
        return {
          name: item.name,
          value: typeof item.value === 'string' ? item.value : formatValue(item.value),
          unit: typeof item.unit === 'string' ? item.unit : '',
          interpretation: typeof item.interpretation === 'string' ? item.interpretation : '',
        }
      }).filter(Boolean)
      : []

    const normalizePercent = (value) => {
      const numeric = Number(value)
      if (!Number.isFinite(numeric)) {
        return 0
      }
      return Math.max(0, Math.min(100, numeric))
    }

    const normalizeHexColor = (value, fallback = '#2563EB') => {
      if (typeof value !== 'string') {
        return fallback
      }
      const normalized = value.trim()
      return /^#[\dA-Fa-f]{6}$/.test(normalized) ? normalized.toUpperCase() : fallback
    }

    const normalizeHighlightRegions = (value) => Array.isArray(value)
      ? value.map((region, index) => {
        if (!isRecord(region) || !isRecord(region.boundingBox)) {
          return null
        }
        return {
          id: typeof region.id === 'string' ? region.id : `lesion-${index + 1}`,
          label: typeof region.label === 'string' ? region.label : `L${index + 1}`,
          colorName: typeof region.colorName === 'string' ? region.colorName : `区域 ${index + 1}`,
          colorHex: normalizeHexColor(region.colorHex),
          priority: Number.isFinite(Number(region.priority)) ? Number(region.priority) : index + 1,
          annotationTitle: typeof region.annotationTitle === 'string' ? region.annotationTitle : '高亮区域',
          annotationMeaning: typeof region.annotationMeaning === 'string' ? region.annotationMeaning : '',
          location: typeof region.location === 'string' ? region.location : '未标注位置',
          severity: typeof region.severity === 'string' ? region.severity : '',
          confidence: normalizeConfidence(region.confidence),
          coveragePercent: normalizePercent(region.coveragePercent),
          estimatedSizeMm: typeof region.estimatedSizeMm === 'number'
            ? Number(region.estimatedSizeMm.toFixed(1))
            : null,
          shape: typeof region.shape === 'string' ? region.shape.toLowerCase() : 'blob',
          rotationDegrees: Number.isFinite(Number(region.rotationDegrees))
            ? Number(region.rotationDegrees)
            : 0,
          contour: Array.isArray(region.contour)
            ? region.contour.map((point) => {
              if (!isRecord(point)) {
                return null
              }
              return {
                xPercent: normalizePercent(point.xPercent),
                yPercent: normalizePercent(point.yPercent),
              }
            }).filter(Boolean)
            : [],
          note: typeof region.note === 'string' ? region.note : '',
          boundingBox: {
            leftPercent: normalizePercent(region.boundingBox.leftPercent),
            topPercent: normalizePercent(region.boundingBox.topPercent),
            widthPercent: normalizePercent(region.boundingBox.widthPercent),
            heightPercent: normalizePercent(region.boundingBox.heightPercent),
          },
        }
      }).filter(Boolean)
      : []

    const normalizeHighlightLegend = (value) => Array.isArray(value)
      ? value.map((item, index) => {
        if (!isRecord(item)) {
          return null
        }
        return {
          colorName: typeof item.colorName === 'string' ? item.colorName : `标记 ${index + 1}`,
          colorHex: normalizeHexColor(item.colorHex),
          meaning: typeof item.meaning === 'string' ? item.meaning : '',
        }
      }).filter(Boolean)
      : []

    const formatAnalysisModeLabel = (value) => {
      if (value === 'PIXEL') {
        return '像素级分析'
      }
      if (value === 'METADATA_ONLY') {
        return '元数据级分析'
      }
      return typeof value === 'string' ? value : ''
    }

    const parseStructuredPayload = (rawPayload) => {
      if (typeof rawPayload !== 'string' || !rawPayload.trim()) {
        return null
      }

      try {
        const parsed = JSON.parse(rawPayload)
        if (!isRecord(parsed)) {
          return null
        }

        if (typeof parsed.errorCode === 'string') {
          return {
            kind: 'error',
            analysis: null,
            report: null,
            summary: parsed.message || '分析失败',
            analysisModeLabel: '',
            keyIndicators: [],
            findings: [],
            recommendations: [],
            highlightRegions: [],
            highlightLegend: [],
            limitations: typeof parsed.detail === 'string' ? [parsed.detail] : [],
            conclusion: '',
            reportContent: '',
          }
        }

        const analysis = isRecord(parsed.analysis) ? parsed.analysis : null
        if (!analysis) {
          return null
        }

        const explicitIndicators = normalizeIndicatorItems(parsed.keyIndicators)
        const fallbackIndicators = extractMetricIndicators(analysis.metrics)
        const highlightRegions = normalizeHighlightRegions(parsed.highlightRegions)
        const explicitLegend = normalizeHighlightLegend(parsed.highlightLegend)
        const highlightLegend = explicitLegend.length
          ? explicitLegend
          : highlightRegions.map((region) => ({
            colorName: region.colorName,
            colorHex: region.colorHex,
            meaning: region.note || `第 ${region.priority} 优先级复核区域`,
          }))

        return {
          kind: isRecord(parsed.report) ? 'generated_report' : 'analysis',
          analysis,
          report: isRecord(parsed.report) ? parsed.report : null,
          summary: typeof parsed.summary === 'string'
            ? parsed.summary
            : (explicitIndicators.length ? explicitIndicators : fallbackIndicators).slice(0, 3).map((item) => `${item.name}: ${item.value}`).join('，'),
          analysisModeLabel: formatAnalysisModeLabel(parsed.analysisMode),
          keyIndicators: explicitIndicators.length ? explicitIndicators : fallbackIndicators,
          findings: normalizeTextList(parsed.findings),
          recommendations: normalizeTextList(parsed.recommendations),
          highlightRegions,
          highlightLegend,
          limitations: normalizeTextList(parsed.limitations),
          conclusion: typeof parsed.conclusion === 'string' ? parsed.conclusion : '',
          reportContent: typeof parsed.reportContent === 'string' ? parsed.reportContent : '',
        }
      } catch (_error) {
        return null
      }
    }

    const restoreHistoryMessage = (message) => {
      if (!isRecord(message) || typeof message.type !== 'string') {
        return null
      }
      const normalizedRequestId = typeof message.requestId === 'string' ? message.requestId : ''
      const normalizedId = (() => {
        if (message.type === 'image' && normalizedRequestId) {
          return buildImageMessageId(normalizedRequestId)
        }
        if (message.type === 'ai_result' && normalizedRequestId) {
          return buildResultMessageId(normalizedRequestId)
        }
        return typeof message.id === 'string' ? message.id : createRequestId()
      })()
      return {
        ...message,
        id: normalizedId,
        saving: false,
      }
    }

    const disconnectSocket = () => {
      if (socketRef.current) {
        socketRef.current.onopen = null
        socketRef.current.onmessage = null
        socketRef.current.onclose = null
        socketRef.current.onerror = null
        socketRef.current.close()
        socketRef.current = null
      }
    }

    const connectSocket = () => {
      disconnectSocket()
      const socket = connectMetricAiSocket()
      socketRef.current = socket
      setSocketStatus('connecting')

      socket.onopen = () => {
        setSocketStatus('connected')
        setMessages((current) => [
          ...current,
          {
            id: createRequestId(),
            role: 'system-message',
            type: 'text',
            content: 'AI 会话已连接，可继续上传医学影像或咨询分析结果。',
            ephemeral: true,
          },
        ])
      }

      socket.onmessage = (event) => {
        try {
          const payload = JSON.parse(event.data)

          if (payload.type === 'processing') {
            setLoading(true)
            return
          }

          if (payload.type === 'connected') {
            return
          }

          if (payload.type === 'error') {
            setLoading(false)
            setMessages((current) => [
              ...current,
              {
                id: createRequestId(),
                role: 'system-message',
                type: 'text',
                content: payload.message || 'AI 会话处理失败，请稍后重试。',
              },
            ])
            return
          }

          if (payload.type === 'ai_response') {
            setLoading(false)
            if (payload.analysisResult) {
              const structuredPayload = parseStructuredPayload(payload.analysisResult)
              const confidence = structuredPayload?.analysis
                ? normalizeConfidence(structuredPayload.analysis.metrics?.confidence || payload.confidence)
                : normalizeConfidence(payload.confidence)
              setMessages((current) => {
                const matchedImageMessage = current
                  .slice()
                  .reverse()
                  .find((item) => item.type === 'image' && item.requestId === (payload.requestId || ''))

                return [
                  ...current,
                  {
                    id: buildResultMessageId(payload.requestId || createRequestId()),
                    requestId: payload.requestId || '',
                    role: 'ai-message',
                    type: 'ai_result',
                    content: structuredPayload?.summary || payload.analysisResult || payload.message || 'AI 已完成分析。',
                    confidence,
                    structuredPayload,
                    sourceImage: matchedImageMessage?.content || null,
                    sourceImagePreview: matchedImageMessage?.persistedContent || matchedImageMessage?.content || null,
                    persistableAnalysis: Boolean(structuredPayload?.analysis),
                    confirmed: false,
                    saving: false,
                    savedAnalysisId: '',
                    reportSaved: false,
                  },
                ]
              })
            } else {
              setMessages((current) => [
                ...current,
                {
                  id: createRequestId(),
                  role: 'ai-message',
                  type: 'text',
                  content: payload.message || 'AI 已收到请求。',
                },
              ])
            }
          }
        } catch (_error) {
          setLoading(false)
          setMessages((current) => [
            ...current,
            {
              id: createRequestId(),
              role: 'system-message',
              type: 'text',
              content: '收到无法解析的服务端消息。',
            },
          ])
        }
      }

      socket.onclose = () => {
        setSocketStatus('disconnected')
      }

      socket.onerror = () => {
        setSocketStatus('error')
        setLoading(false)
      }
    }

    const syncConversationContext = async () => {
      setHistoryReady(false)
      try {
        const response = await metricApi.getConversationHistory(getConversationId(), {
          hospitalId: getHospitalId(),
          patientName,
        })
        if (!active) {
          return
        }
        const restoredMessages = Array.isArray(response?.messages)
          ? response.messages.map(restoreHistoryMessage).filter(Boolean)
          : []
        const rawConfirmedId = typeof response?.confirmedResultMessageId === 'string' ? response.confirmedResultMessageId : ''
        const normalizedConfirmedId = restoredMessages.find((message) => message.id === rawConfirmedId)?.id
          || restoredMessages.find((message) => message.type === 'ai_result' && message.requestId === rawConfirmedId)?.id
          || ''
        setMessages(restoredMessages)
        setConfirmedResultMessageId(normalizedConfirmedId)
      } catch (error) {
        console.error('加载对话历史失败:', error)
        if (active) {
          setMessages([])
          setConfirmedResultMessageId('')
          notifier.error(error.message || '历史对话加载失败，当前为新会话。')
        }
      } finally {
        if (active) {
          setHistoryReady(true)
          connectSocket()
          scrollToBottom()
        }
      }
    }

    syncConversationContext()

    return () => {
      active = false
      if (persistTimerRef.current) {
        window.clearTimeout(persistTimerRef.current)
      }
      persistConversation().catch((error) => {
        console.error('组件卸载时保存对话历史失败:', error)
      })
      disconnectSocket()
    }
  }, [patientId, patientName])

  const sendSocketPayload = (payload) => {
    if (!socketRef.current || socketRef.current.readyState !== WebSocket.OPEN) {
      setMessages((current) => [
        ...current,
        {
          id: createRequestId(),
          role: 'system-message',
          type: 'text',
          content: 'WebSocket 连接未建立，无法发送到 AI Agent。',
        },
      ])
      return false
    }

    setLoading(true)
    socketRef.current.send(JSON.stringify(payload))
    return true
  }

  const buildBasePayload = () => ({
    requestId: createRequestId(),
    patientId,
    patientName,
    hospitalId: getHospitalId(),
  })

  const hexToRgba = (hex, alpha = 0.18) => {
    if (typeof hex !== 'string' || !/^#[\dA-Fa-f]{6}$/.test(hex.trim())) {
      return `rgba(37, 99, 235, ${alpha})`
    }
    const normalized = hex.trim()
    const red = Number.parseInt(normalized.slice(1, 3), 16)
    const green = Number.parseInt(normalized.slice(3, 5), 16)
    const blue = Number.parseInt(normalized.slice(5, 7), 16)
    return `rgba(${red}, ${green}, ${blue}, ${alpha})`
  }

  const getHighlightLegendItems = (structuredPayload) => {
    if (Array.isArray(structuredPayload?.highlightLegend) && structuredPayload.highlightLegend.length) {
      return structuredPayload.highlightLegend
    }
    if (Array.isArray(structuredPayload?.highlightRegions)) {
      return structuredPayload.highlightRegions.map((region) => ({
        colorName: region.colorName,
        colorHex: region.colorHex,
        meaning: region.annotationMeaning || region.note || `第 ${region.priority || 1} 优先级复核区域`,
      }))
    }
    return []
  }

  const findReferenceImageForResult = (message) => {
    if (typeof message?.sourceImage === 'string' && message.sourceImage) {
      return message.sourceImage
    }
    if (!message?.requestId) {
      return null
    }
    const messageIndex = messages.findIndex((item) => item.id === message.id)
    const searchPool = messageIndex > 0 ? messages.slice(0, messageIndex).reverse() : [...messages].reverse()
    const matched = searchPool.find((item) => item.type === 'image' && item.requestId === message.requestId)
    return matched?.content || null
  }

  const handleImageUpload = (event) => {
    const files = event.target.files
    if (!files?.length) {
      return
    }

    Array.from(files).forEach((file) => {
      const requestId = createRequestId()
      const reader = new FileReader()
      reader.onload = async (loadEvent) => {
        const imageUrl = loadEvent.target?.result
        if (!imageUrl) {
          return
        }

        const persistedContent = await createPersistableImagePreview(imageUrl)

        setMessages((current) => [
          ...current,
          {
            id: buildImageMessageId(requestId),
            requestId,
            role: 'doctor-message',
            type: 'image',
            content: imageUrl,
            persistedContent,
            imageType,
            imageDate: new Date().toISOString().split('T')[0],
          },
        ])

        sendSocketPayload({
          ...buildBasePayload(),
          requestId,
          type: 'image',
          imageData: imageUrl,
          imageType,
        })
      }
      reader.readAsDataURL(file)
    })

    event.target.value = ''
  }

  const openUploadDialog = () => {
    uploadInputRef.current?.click()
  }

  const sendMessage = () => {
    const text = inputMessage.trim()
    if (!text) {
      return
    }

    setMessages((current) => [
      ...current,
      {
        id: createRequestId(),
        role: 'doctor-message',
        type: 'text',
        content: text,
      },
    ])
    setInputMessage('')
    sendSocketPayload({
      ...buildBasePayload(),
      type: 'chat',
      message: text,
    })
  }

  const getConfirmedResultMessage = () => {
    if (confirmedResultMessageId) {
      const matched = messages.find((message) => message.id === confirmedResultMessageId && message.confirmed)
      if (matched) {
        return matched
      }
    }
    return [...messages].reverse().find((message) => message.type === 'ai_result' && message.confirmed) || null
  }

  const buildPersistableAnalysis = (message) => {
    const analysis = message.structuredPayload?.analysis
    if (!analysis || typeof analysis !== 'object') {
      return null
    }

    const now = new Date().toISOString()
    return {
      ...analysis,
      hospitalId: analysis.hospitalId || getHospitalId(),
      patientId: analysis.patientId || patientId,
      patientName: analysis.patientName || patientName,
      imageId: analysis.imageId || `IMG-${patientId || Date.now()}`,
      status: analysis.status || 'completed',
      createdAt: analysis.createdAt || now,
      completedAt: analysis.completedAt || now,
      errorMessage: analysis.errorMessage || null,
    }
  }

  const buildPersistableReport = (message) => {
    const report = message.structuredPayload?.report
    if (!report || typeof report !== 'object') {
      return null
    }

    const analysisId = message.savedAnalysisId || buildPersistableAnalysis(message)?.id
    if (!analysisId) {
      return null
    }

    const now = new Date().toISOString()
    return {
      ...report,
      hospitalId: report.hospitalId || getHospitalId(),
      patientId: report.patientId || patientId,
      patientName: report.patientName || patientName,
      analysisIds: [analysisId],
      reportType: report.reportType || `${imageType}_AI_REPORT`,
      status: report.status || 'generated',
      createdAt: report.createdAt || now,
      generatedAt: report.generatedAt || now,
      errorMessage: report.errorMessage || null,
    }
  }

  const confirmResult = async (messageId) => {
    const targetMessage = messages.find((message) => message.id === messageId)
    if (!targetMessage || targetMessage.confirmed || targetMessage.saving) {
      return
    }

    const analysisPayload = buildPersistableAnalysis(targetMessage)
    if (!analysisPayload) {
      notifier.warning('当前结果不包含可保存的结构化分析数据。')
      return
    }

    setMessages((current) => current.map((message) => (
      message.id === messageId ? { ...message, saving: true } : message
    )))

    try {
      const response = await metricApi.createAnalysisResult(analysisPayload)
      const savedAnalysisId = response?.id || analysisPayload.id
      setMessages((current) => [
        ...current.map((message) => (
          message.id === messageId
            ? { ...message, confirmed: true, saving: false, savedAnalysisId }
            : message
        )),
        {
          id: createRequestId(),
          role: 'system-message',
          type: 'text',
          content: '分析结果已确认，并已同步到分析结果管理。',
        },
      ])
      setConfirmedResultMessageId(messageId)
      await persistConversation()
    } catch (error) {
      setMessages((current) => current.map((message) => (
        message.id === messageId ? { ...message, saving: false } : message
      )))
      notifier.error(error.message || '保存分析结果失败。')
    }
  }

  const generateReport = async (messageId = '') => {
    const message = messageId
      ? messages.find((item) => item.id === messageId && item.type === 'ai_result')
      : getConfirmedResultMessage()
    if (!message) {
      return
    }

    if (!message.confirmed) {
      notifier.warning('请先确认当前分析结果，再生成报表。')
      return
    }

    if (message.reportSaved) {
      navigate(`/metric/reports/list?patientId=${encodeURIComponent(patientId)}&patientName=${encodeURIComponent(patientName)}&generate=true`)
      return
    }

    const reportPayload = buildPersistableReport(message)
    if (!reportPayload) {
      notifier.warning('当前结果不包含可保存的报表数据，请先完成一次结构化分析。')
      return
    }

    setGeneratingReportMessageId(message.id)
    try {
      await metricApi.createReport(reportPayload)
      setMessages((current) => [
        ...current.map((item) => (
          item.id === message.id ? { ...item, reportSaved: true } : item
        )),
        {
          id: createRequestId(),
          role: 'system-message',
          type: 'text',
          content: '报表已生成，并已同步到报表管理。',
        },
      ])
      await persistConversation()
      navigate(`/metric/reports/list?patientId=${encodeURIComponent(patientId)}&patientName=${encodeURIComponent(patientName)}&generate=true`)
    } catch (error) {
      notifier.error(error.message || '生成报表失败。')
    } finally {
      setGeneratingReportMessageId('')
    }
  }

  const clearChat = async () => {
    const confirmed = await new Promise((resolve) => {
      modal.confirm({
        title: '确定要清空聊天记录吗？',
        okText: '清空',
        okButtonProps: { danger: true },
        cancelText: '取消',
        onOk: () => resolve(true),
        onCancel: () => resolve(false),
      })
    })
    if (!confirmed) {
      return
    }

    suppressPersistenceRef.current = true
    setMessages([])
    setLoading(false)
    setConfirmedResultMessageId('')
    setGeneratingReportMessageId('')

    try {
      await metricApi.clearConversationHistory(getConversationId(), getHospitalId())
    } catch (error) {
      console.error('清空对话历史失败:', error)
      notifier.error(error.message || '已清空当前界面，但删除历史记录失败。')
    } finally {
      suppressPersistenceRef.current = false
    }
  }

  const hasConfirmedResult = Boolean(getConfirmedResultMessage())
  const isGeneratingAnyReport = Boolean(generatingReportMessageId)

  if (!hasContext) {
    return (
      <MissingContextGuard
        message="缺少患者信息，无法开始影像分析"
        detail="影像分析会话必须绑定到具体患者，请从患者列表选择患者后重试。"
      />
    )
  }

  return (
    <section className="chat-page">
      <div className="chat-topbar">
        <button type="button" className="button button-secondary" onClick={goBack}>
          返回
        </button>
        <div>
          <h2>医学影像分析 - {patientName}</h2>
          <p>患者 ID: {patientId || '-'}</p>
        </div>
        <span className={`connection-pill ${socketStatus}`}>{socketStatus}</span>
      </div>

      <div className="chat-card">
        <div className="chat-scroll" ref={chatScrollRef}>
          <div className="message-row system">
            <div className="message-bubble system">
              欢迎使用医学影像 AI 分析系统。AI Agent 仅支持医疗影像分析、指标解读与报表生成，不提供闲聊或其他通用问答。
            </div>
          </div>

          {messages.map((message) => {
            const linkedImage = message.type === 'ai_result' ? findReferenceImageForResult(message) : null
            const highlightRegions = Array.isArray(message.structuredPayload?.highlightRegions)
              ? message.structuredPayload.highlightRegions
              : []
            const highlightLegend = getHighlightLegendItems(message.structuredPayload)
            const hasImagePreview = Boolean(linkedImage)
            const hasHighlightDetails = Boolean(highlightRegions.length || highlightLegend.length)
            const glowFilterId = `highlightGlow-${message.id}`

            return (
              <div key={message.id} className={`message-row ${message.role === 'doctor-message' ? 'doctor' : message.role === 'ai-message' ? 'ai' : 'system'}`}>
                <div className={`message-bubble ${message.type === 'ai_result' ? 'ai-result' : message.role === 'doctor-message' ? 'doctor' : message.role === 'ai-message' ? 'ai' : 'system'}`}>
                  {message.type === 'image' ? (
                    <div className="image-message">
                      <img src={message.content} alt="医学影像" />
                      <small>{message.imageType} · {message.imageDate}</small>
                    </div>
                  ) : message.type === 'ai_result' ? (
                    <div className="ai-result-card">
                      <div className="ai-result-header">
                        <div>
                          <h3>AI 分析结果</h3>
                          <p>{message.structuredPayload?.summary || message.content}</p>
                        </div>
                        <div className="ai-result-meta">
                          <span>{message.structuredPayload?.analysisModeLabel || '结构化分析'}</span>
                          <span>置信度 {message.confidence != null ? `${message.confidence}%` : '未提供'}</span>
                        </div>
                      </div>
                      {hasImagePreview || hasHighlightDetails ? (
                        <div className="highlight-visual-panel">
                          {linkedImage ? (
                            <div className="highlight-preview-shell">
                              <div className="highlight-preview-meta">
                                <strong>原图标注预览</strong>
                                <small>
                                  {highlightRegions.length
                                    ? '高亮颜色直接叠加在上传影像上，颜色越靠前表示复核优先级越高。'
                                    : '当前结果未生成可视高亮，但这里会保留原始上传影像用于对照。'}
                                </small>
                              </div>
                              <div className="highlight-preview">
                                <img src={linkedImage} alt="病灶高亮预览" />
                                {highlightRegions.length ? (
                                  <svg
                                    className="highlight-svg-layer"
                                    viewBox="0 0 100 100"
                                    preserveAspectRatio="none"
                                    aria-hidden="true"
                                  >
                                    <defs>
                                      <filter id={glowFilterId} x="-40%" y="-40%" width="180%" height="180%">
                                        <feGaussianBlur stdDeviation="1.35" result="softGlow" />
                                        <feMerge>
                                          <feMergeNode in="softGlow" />
                                          <feMergeNode in="SourceGraphic" />
                                        </feMerge>
                                      </filter>
                                    </defs>
                                    {highlightRegions.map((region, index) => {
                                      const visual = buildRegionVisual(region, index)
                                      return (
                                        <g key={`${message.id}-${region.id}`} className="highlight-svg-region">
                                          <g transform={`rotate(${visual.rotationDegrees} ${visual.centerX} ${visual.centerY})`} filter={`url(#${glowFilterId})`}>
                                            <path
                                              d={visual.outerPath}
                                              fill={hexToRgba(region.colorHex, 0.36)}
                                              stroke={hexToRgba(region.colorHex, 0.9)}
                                              strokeWidth="0.75"
                                              className="highlight-svg-shape"
                                            />
                                            <path
                                              d={visual.innerPath}
                                              fill={hexToRgba(region.colorHex, 0.22)}
                                              stroke={hexToRgba(region.colorHex, 0.48)}
                                              strokeWidth="0.42"
                                              className="highlight-svg-shape-inner"
                                            />
                                          </g>
                                          <polyline
                                            points={visual.label.linePoints}
                                            fill="none"
                                            stroke={hexToRgba(region.colorHex, 0.88)}
                                            strokeWidth="0.48"
                                            strokeLinecap="round"
                                            strokeLinejoin="round"
                                            className="highlight-svg-callout-line"
                                          />
                                          <rect
                                            x={visual.label.x}
                                            y={visual.label.y}
                                            width={visual.label.width}
                                            height={visual.label.height}
                                            rx="2.8"
                                            fill="rgba(2, 6, 23, 0.42)"
                                            stroke={hexToRgba(region.colorHex, 0.46)}
                                            strokeWidth="0.22"
                                            className="highlight-svg-label-box"
                                          />
                                          <text
                                            x={visual.label.x + 1.6}
                                            y={visual.label.y + 3.45}
                                            className="highlight-svg-label-text"
                                          >
                                            <tspan fill={region.colorHex}>{visual.label.title}</tspan>
                                            <tspan
                                              x={visual.label.x + 1.6}
                                              dy="3.05"
                                              fill="rgba(255,255,255,0.92)"
                                              className="highlight-svg-label-subtext"
                                            >
                                              {visual.label.subtitle}
                                            </tspan>
                                          </text>
                                        </g>
                                      )
                                    })}
                                  </svg>
                                ) : null}
                              </div>
                            </div>
                          ) : null}
                          <div className="highlight-detail-panel">
                            <div className="result-list-block compact">
                              <h4>颜色声明</h4>
                              {highlightLegend.length ? (
                                <div className="highlight-legend-list">
                                  {highlightLegend.map((item, index) => (
                                    <div key={`${message.id}-legend-${item.colorHex}-${index}`} className="highlight-legend-item">
                                      <span
                                        className="highlight-color-chip"
                                        style={{ backgroundColor: item.colorHex }}
                                        aria-hidden="true"
                                      />
                                      <div>
                                        <strong>{item.colorName}</strong>
                                        <p>{item.meaning}</p>
                                      </div>
                                    </div>
                                  ))}
                                </div>
                              ) : (
                                <p className="highlight-empty-note">当前结果未输出颜色图例。</p>
                              )}
                            </div>
                            <div className="result-list-block compact">
                              <h4>标注解释</h4>
                              {highlightRegions.length ? (
                                <div className="highlight-region-list">
                                  {highlightRegions.map((region) => (
                                    <article
                                      key={`${message.id}-${region.id}-detail`}
                                      className="highlight-region-card"
                                      style={{ borderColor: hexToRgba(region.colorHex, 0.3) }}
                                    >
                                      <div className="highlight-region-card-header">
                                        <span
                                          className="highlight-region-badge"
                                          style={{
                                            backgroundColor: hexToRgba(region.colorHex, 0.16),
                                            color: region.colorHex,
                                          }}
                                        >
                                          {region.colorName}{region.label}
                                        </span>
                                        <strong>{region.location}</strong>
                                      </div>
                                      <strong className="highlight-region-title">{region.annotationTitle}</strong>
                                      <p>{region.annotationMeaning || region.note || '已生成区域说明。'}</p>
                                      <small>
                                        {region.estimatedSizeMm != null ? `范围 ${region.estimatedSizeMm} mm` : '范围未提供'}
                                        {' · '}
                                        覆盖 {region.coveragePercent}%
                                        {region.severity ? ` · ${region.severity}` : ''}
                                        {region.confidence != null ? ` · 置信度 ${region.confidence}%` : ''}
                                      </small>
                                    </article>
                                  ))}
                                </div>
                              ) : (
                                <p className="highlight-empty-note">当前分析未识别出可直接高亮渲染的区域。</p>
                              )}
                            </div>
                          </div>
                        </div>
                      ) : null}
                      {message.structuredPayload?.keyIndicators?.length ? (
                        <div className="metric-grid">
                          {message.structuredPayload.keyIndicators.map((indicator, index) => (
                            <div key={`${message.id}-${indicator.name}-${index}`} className="metric-card">
                              <span>{indicator.name}</span>
                              <strong>{indicator.value}</strong>
                              {indicator.unit ? <small>{indicator.unit}</small> : null}
                              {indicator.interpretation ? <small>{indicator.interpretation}</small> : null}
                            </div>
                          ))}
                        </div>
                      ) : null}
                      {message.structuredPayload?.findings?.length ? (
                        <div className="result-list-block">
                          <h4>主要发现</h4>
                          <ul>
                            {message.structuredPayload.findings.map((item) => (
                              <li key={`${message.id}-${item}`}>{item}</li>
                            ))}
                          </ul>
                        </div>
                      ) : null}
                      {message.structuredPayload?.recommendations?.length ? (
                        <div className="result-list-block">
                          <h4>处理建议</h4>
                          <ul>
                            {message.structuredPayload.recommendations.map((item) => (
                              <li key={`${message.id}-${item}`}>{item}</li>
                            ))}
                          </ul>
                        </div>
                      ) : null}
                      {message.structuredPayload?.limitations?.length ? (
                        <div className="result-list-block">
                          <h4>结果声明</h4>
                          <ul>
                            {message.structuredPayload.limitations.map((item) => (
                              <li key={`${message.id}-${item}`}>{item}</li>
                            ))}
                          </ul>
                        </div>
                      ) : null}
                      {message.structuredPayload?.conclusion ? (
                        <div className="result-list-block">
                          <h4>综合结论</h4>
                          <p>{message.structuredPayload.conclusion}</p>
                        </div>
                      ) : null}
                      {message.structuredPayload?.reportContent ? (
                        <div className="result-list-block">
                          <div className="report-preview-header">
                            <h4>报表预览</h4>
                            <small>生成后的 PDF 会包含高亮附图、颜色说明和详细明细。</small>
                          </div>
                          <pre className="report-preview">{message.structuredPayload.reportContent}</pre>
                        </div>
                      ) : null}
                      <div className="result-card-actions">
                        <span>
                          {message.confirmed
                            ? '分析结果已保存，可继续上传复查影像，新的分析不会覆盖当前已确认结果。'
                            : message.persistableAnalysis
                              ? '可保存到分析结果管理'
                              : '当前结果不含可保存的结构化数据'}
                        </span>
                        <div className="result-card-action-buttons">
                          <button
                            type="button"
                            className="button button-primary small"
                            disabled={message.confirmed || message.saving || !message.persistableAnalysis}
                            onClick={() => confirmResult(message.id)}
                          >
                            {message.confirmed ? '已确认' : message.saving ? '保存中...' : '确认结果'}
                          </button>
                          <button
                            type="button"
                            className="button button-secondary small"
                            disabled={!message.confirmed || generatingReportMessageId === message.id || !message.structuredPayload?.report}
                            onClick={() => generateReport(message.id)}
                          >
                            {message.reportSaved
                              ? '查看报表'
                              : generatingReportMessageId === message.id
                                ? '报表生成中...'
                                : '生成报表'}
                          </button>
                          <button
                            type="button"
                            className="button button-secondary small"
                            onClick={openUploadDialog}
                          >
                            继续上传复查影像
                          </button>
                        </div>
                      </div>
                    </div>
                  ) : (
                    <div className="text-message">{message.content}</div>
                  )}
                </div>
              </div>
            )
          })}

          {loading ? (
            <div className="message-row ai">
              <div className="message-bubble ai">AI 正在处理中...</div>
            </div>
          ) : null}
        </div>

        <div className="chat-toolbar">
          <input
            ref={uploadInputRef}
            type="file"
            accept="image/*"
            hidden
            multiple
            onChange={handleImageUpload}
          />
          <Button onClick={openUploadDialog}>上传影像</Button>
          <Select
            value={imageType}
            onChange={setImageType}
            style={{ width: 140 }}
            options={[
              { value: 'XRAY', label: 'X射线' },
              { value: 'CT', label: 'CT' },
              { value: 'MRI', label: 'MRI' },
              { value: 'ULTRASOUND', label: '超声' },
              { value: 'OTHER', label: '其他' },
            ]}
          />
        </div>
        {hasConfirmedResult ? (
          <div className="follow-up-hint">
            已确认结果仍会保留在当前患者会话中，你可以直接继续上传复查影像并生成新的分析轮次。
          </div>
        ) : null}

        <div className="chat-input-row">
          <input
            value={inputMessage}
            onChange={(event) => setInputMessage(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter') {
                event.preventDefault()
                sendMessage()
              }
            }}
            placeholder="输入影像说明、指标问题或上传医学影像..."
          />
          <button type="button" className="button button-primary" disabled={socketStatus !== 'connected'} onClick={sendMessage}>
            发送
          </button>
        </div>
      </div>

      <div className="bottom-action-bar">
        <button type="button" className="button button-secondary" onClick={openUploadDialog}>
          继续上传影像
        </button>
        <button type="button" className="button button-primary" disabled={!hasConfirmedResult || isGeneratingAnyReport} onClick={() => generateReport()}>
          {isGeneratingAnyReport ? '报表保存中...' : '生成当前已确认报表'}
        </button>
        <button type="button" className="button button-secondary" onClick={clearChat}>
          清空聊天
        </button>
      </div>
    </section>
  )
}
