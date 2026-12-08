export function normalizeAnalysisResult(result) {
  const metrics = result.metrics && typeof result.metrics === 'object' ? result.metrics : null
  const detailItems = metrics
    ? Object.entries(metrics)
      .filter(([key, value]) => key !== 'kind' && value != null && value !== '')
      .flatMap(([key, value]) => {
        if (Array.isArray(value)) {
          return [{ label: key, value: value.join('、') }]
        }
        if (value && typeof value === 'object') {
          return Object.entries(value).map(([nestedKey, nestedValue]) => ({
            label: `${key}.${nestedKey}`,
            value: nestedValue == null ? '-' : `${nestedValue}`,
          }))
        }
        return [{ label: key, value: `${value}` }]
      })
    : []

  const confidence = typeof metrics?.confidence === 'number'
    ? Math.round(metrics.confidence <= 1 ? metrics.confidence * 100 : metrics.confidence)
    : null

  const summary = result.summary
    || detailItems.slice(0, 3).map((item) => `${item.label}: ${item.value}`).join('，')
    || result.errorMessage
    || '暂无分析摘要'

  return {
    id: result.id,
    analysisType: result.imageType || metrics?.imageType || metrics?.type || '影像分析',
    analysisDate: result.completedAt || result.createdAt,
    result: summary,
    doctorDiagnosis: result.doctorDiagnosis || result.diagnosis || '',
    detailItems,
    rawMetricsText: result.metrics ? JSON.stringify(result.metrics, null, 2) : '',
    detailSearchText: detailItems.map((item) => `${item.label} ${item.value}`).join(' '),
    confidence,
    status: result.status || 'completed',
    statusText: {
      completed: '已完成',
      success: '已完成',
      pending: '待处理',
      running: '分析中',
      failed: '失败',
    }[result.status] || result.status || '已完成',
  }
}
