import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react'
import ResearchMaskViewer from '../components/ResearchMaskViewer.jsx'
import { authStore } from '../lib/auth.js'
import { createResearchApi, getResearchSessionKey } from '../lib/researchApi.js'
import { assertResearchAssociationResult, assertResearchUploadResult, validateResearchFile } from '../lib/researchContract.js'
import { researchSha256 } from '../lib/researchPixels.js'
import './research-segmentation.css'

const STATUS_LABELS = { pending: '待完成', completed: '已完成（科研）', limited: '受限 · 待复核', failed: '失败 / 质量未通过' }
const displayTime = (value) => new Date(value).toLocaleString('zh-CN', { hour12: false })
const describeError = (error) => `${error.status === undefined || error.status === null ? '' : `HTTP ${error.status} · `}${error.code ? `${error.code}：` : ''}${error.message}`

function readRawDataUrl(file, signal) {
  validateResearchFile(file)
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    const abort = () => reader.abort()
    const finish = (callback, value) => {
      signal.removeEventListener('abort', abort)
      reader.onload = reader.onerror = reader.onabort = null
      callback(value)
    }
    reader.onload = () => finish(resolve, reader.result)
    reader.onerror = () => finish(reject, new Error('无法读取原始图片，请重新选择文件。'))
    reader.onabort = () => finish(reject, new DOMException('读取图片已取消。', 'AbortError'))
    signal.addEventListener('abort', abort, { once: true })
    if (signal.aborted) finish(reject, new DOMException('读取图片已取消。', 'AbortError'))
    else reader.readAsDataURL(file) // Raw bytes only: no canvas resize, compression or inferred identity.
  })
}

export default function ResearchSegmentationPage() {
  const sessionKey = useSyncExternalStore(authStore.subscribe, getResearchSessionKey, getResearchSessionKey)
  if (!authStore.getToken()) return <div className="research-sandbox"><p className="rs-warning">请先使用平台账号登录。</p></div>
  // Remount on any user/token change: no previous account's state survives a token refresh or switch.
  return <ResearchWorkspace key={sessionKey} sessionKey={sessionKey} />
}

function ResearchWorkspace({ sessionKey }) {
  const api = useMemo(() => createResearchApi({ sessionKey }), [sessionKey])
  const lifetime = useRef(null)
  const selectionRequest = useRef(null)
  const selectedIdRef = useRef(null)
  const mutationRef = useRef('')
  const historyLoadingRef = useRef(false)
  const [file, setFile] = useState(null)
  const [fileInputVersion, setFileInputVersion] = useState(0)
  const [uncertainUpload, setUncertainUpload] = useState(false)
  const [history, setHistory] = useState([])
  const [historyLoaded, setHistoryLoaded] = useState(false)
  const [historyLoading, setHistoryLoading] = useState(false)
  const [historyError, setHistoryError] = useState('')
  const [patients, setPatients] = useState([])
  const [patientsLoaded, setPatientsLoaded] = useState(false)
  const [patientsLoading, setPatientsLoading] = useState(false)
  const [patientsError, setPatientsError] = useState('')
  const [selectedId, setSelectedId] = useState(null)
  const [result, setResult] = useState(null)
  const [recordLoading, setRecordLoading] = useState(false)
  const [patientChoice, setPatientChoice] = useState('')
  const [mutation, setMutation] = useState('')
  const [actionError, setActionError] = useState('')
  const [notice, setNotice] = useState('')

  const active = () => lifetime.current && !lifetime.current.signal.aborted && getResearchSessionKey() === sessionKey
  const chooseSnapshot = (snapshot) => {
    selectedIdRef.current = snapshot ? snapshot.id : null
    setSelectedId(snapshot ? snapshot.id : null)
    setResult(snapshot)
    setPatientChoice(snapshot && snapshot.patientId !== null ? snapshot.patientId : '')
  }
  const upsert = (snapshot) => {
    setHistory((previous) => {
      const index = previous.findIndex((entry) => entry.id === snapshot.id)
      return index === -1 ? [snapshot, ...previous] : previous.map((entry) => entry.id === snapshot.id ? snapshot : entry)
    })
    chooseSnapshot(snapshot)
  }
  const clearFile = () => { setFile(null); setFileInputVersion((version) => version + 1) }

  async function refreshHistory() {
    if (!active() || mutationRef.current || historyLoadingRef.current) return
    historyLoadingRef.current = true
    setHistoryLoading(true)
    setHistoryError('')
    try {
      const snapshots = await api.getResults({ signal: lifetime.current.signal })
      if (!active()) return
      setHistory(snapshots)
      setHistoryLoaded(true)
      if (selectedIdRef.current !== null) {
        if (snapshots.some((snapshot) => snapshot.id === selectedIdRef.current)) {
          // Read the detail endpoint again, including the actual association audit.
          await selectResult(selectedIdRef.current, { refreshingHistory: true })
        } else {
          selectionRequest.current?.abort()
          setRecordLoading(false)
          chooseSnapshot(null)
        }
      }
    } catch (error) {
      if (active() && error.name !== 'AbortError') setHistoryError(describeError(error))
    } finally {
      if (active()) {
        historyLoadingRef.current = false
        setHistoryLoading(false)
      }
    }
  }

  async function refreshPatients() {
    if (!active()) return
    setPatientsLoading(true)
    setPatientsError('')
    setPatientsLoaded(false)
    try {
      const allowed = await api.getTestPatients({ signal: lifetime.current.signal })
      if (!active()) return
      setPatients(allowed)
      setPatientsLoaded(true)
    } catch (error) {
      if (active() && error.name !== 'AbortError') setPatientsError(describeError(error))
    } finally {
      if (active()) setPatientsLoading(false)
    }
  }

  useEffect(() => {
    const controller = new AbortController()
    lifetime.current = controller
    const unsubscribe = authStore.subscribe(() => {
      if (getResearchSessionKey() !== sessionKey) {
        controller.abort()
        selectionRequest.current?.abort()
        setHistory([])
        setPatients([])
        chooseSnapshot(null)
        clearFile()
        setActionError('')
        setHistoryError('')
        setPatientsError('')
        setNotice('')
      }
    })
    refreshHistory()
    refreshPatients()
    return () => {
      unsubscribe()
      controller.abort()
      selectionRequest.current?.abort()
    }
    // All requests and state belong to this keyed session, never to a global API/cache.
  }, [api, sessionKey])

  function beginMutation(kind) {
    if (!active() || mutationRef.current || historyLoadingRef.current || recordLoading) return false
    mutationRef.current = kind
    setMutation(kind)
    setActionError('')
    setNotice('')
    return true
  }
  function endMutation() {
    if (!active()) return
    mutationRef.current = ''
    setMutation('')
  }

  async function selectResult(id, { refreshingHistory = false } = {}) {
    if (!active() || mutationRef.current || (historyLoadingRef.current && !refreshingHistory)) return
    selectionRequest.current?.abort()
    const controller = new AbortController()
    selectionRequest.current = controller
    selectedIdRef.current = id
    setSelectedId(id)
    setResult(null)
    setActionError('')
    setNotice('')
    setRecordLoading(true)
    try {
      const snapshot = await api.getResult(id, { signal: controller.signal })
      if (active() && !controller.signal.aborted && selectedIdRef.current === id) upsert(snapshot)
    } catch (error) {
      if (active() && !controller.signal.aborted && error.name !== 'AbortError') setActionError(`${describeError(error)} 请刷新科研历史核对。`)
    } finally {
      if (active() && !controller.signal.aborted) setRecordLoading(false)
    }
  }

  async function submit(event) {
    event.preventDefault()
    if (!file || uncertainUpload || !beginMutation('segment')) return
    let sent = false
    let uploadSha256 = null
    try {
      uploadSha256 = await researchSha256(await file.arrayBuffer())
      if (!active()) return
      let imageDataUrl = await readRawDataUrl(file, lifetime.current.signal)
      if (!active()) return
      sent = true
      const snapshot = await api.segment(imageDataUrl, { signal: lifetime.current.signal })
      imageDataUrl = null
      if (!active()) return
      assertResearchUploadResult(snapshot, uploadSha256)
      upsert(snapshot)
      clearFile()
      setNotice(`已收到服务端科研记录（${STATUS_LABELS[snapshot.status]}）；可保持未关联。质量 PASS 不是医学验收，受限/失败证据仍保留供复核。`)
    } catch (error) {
      if (!active() || error.name === 'AbortError') return
      let retained = false
      let invalidRecord = ''
      if (error.result !== null && error.result !== undefined) {
        try {
          const snapshot = assertResearchUploadResult(error.result, uploadSha256)
          upsert(snapshot)
          clearFile()
          retained = true
        } catch (_contractError) {
          invalidRecord = ' 返回的失败记录契约不完整，未作为合法结果展示。'
        }
      }
      if (error.ambiguous || (sent && !retained && error.code === 'RESEARCH_CONTRACT_MISMATCH')) setUncertainUpload(true)
      setActionError(`${describeError(error)}${invalidRecord}${retained
        ? ' 服务返回的失败记录已保留在本页历史中；不会补造 mask。'
        : sent ? ' 请刷新科研历史核对是否已产生记录；不会自动重发上传。' : ''}`)
    } finally { endMutation() }
  }

  async function associate(patientId) {
    if (!result || result.status === 'pending' || result.patientId === patientId || !beginMutation('associate')) return
    const previous = result
    try {
      const snapshot = await api.associate(previous.id, patientId, { signal: lifetime.current.signal })
      if (!active()) return
      assertResearchAssociationResult(previous, snapshot, patientId)
      upsert(snapshot)
      setNotice(patientId === null ? '已收到服务端解绑记录；原分割无需重跑。' : '已收到服务端关联记录；仅为虚构测试档案关联，不是影像所属身份认定。')
    } catch (error) {
      if (active() && error.name !== 'AbortError') setActionError(`${describeError(error)} 请刷新科研历史核对；不会自动重复关联操作。`)
    } finally { endMutation() }
  }

  async function deleteResult(snapshot) {
    if (!active() || mutationRef.current || historyLoadingRef.current || recordLoading) return
    if (!window.confirm(`删除科研记录 ${snapshot.id} 及其私有演示工件？\n此操作不可撤销，不删除冻结研究源资产，也不产生临床登记。`)) return
    if (!beginMutation('delete')) return
    try {
      await api.deleteResult(snapshot.id, { signal: lifetime.current.signal })
      if (!active()) return
      setHistory((previous) => previous.filter((entry) => entry.id !== snapshot.id))
      if (selectedIdRef.current === snapshot.id) chooseSnapshot(null)
      setNotice('服务端已确认删除该科研记录。')
    } catch (error) {
      if (active() && error.name !== 'AbortError') setActionError(`${describeError(error)} 请刷新科研历史核对；未将记录从本页移除，不会自动重试删除。`)
    } finally { endMutation() }
  }

  if (getResearchSessionKey() !== sessionKey) return null
  const busy = Boolean(mutation)
  const locked = busy || historyLoading || recordLoading
  const associationLocked = locked || result?.status === 'pending'
  const currentPatient = result && patients.find((patient) => patient.id === result.patientId)
  const choiceAllowed = patientsLoaded && patients.some((patient) => patient.id === patientChoice)

  return (
    <div className="research-sandbox">
      <div className="rs-row rs-title-row">
        <h1>MoE U-Net 科研分割查看</h1>
        <span className="rs-pill">ULTRASOUND · research</span>
      </div>
      <div className="rs-warning">
        <strong>仅科研与软件联调，不能用于诊断或治疗。</strong><br />
        不进入患者分析/报告登记，不提供 PDF、分享或临床确认。加载成功、质量 PASS 和人工看图均不代表医学验收。
      </div>
      <p className="rs-muted">独立科研服务默认关闭（METRIC_RESEARCH_SEGMENTATION_ENABLED）；由服务端配置启用。实际 HTTP、资源授权与浏览器像素坐标验收尚未完成，不代表临床就绪。</p>

      <section className="rs-card" aria-labelledby="rs-upload-heading">
        <form onSubmit={submit}>
          <div className="rs-row">
            <div><h2 id="rs-upload-heading">上传非敏感超声栅格图</h2><p className="rs-muted">公开 Validation 或另行确认有权使用的科研图；不得上传封存 Test 或真实敏感病历。先分割，再可选关联。</p></div>
            <div className="rs-controls">
              <label className={`rs-button rs-file-button${busy ? ' rs-disabled' : ''}`}>
                选择图片
                <input key={fileInputVersion} type="file" accept="image/png,image/jpeg" disabled={busy} aria-label="选择原始 PNG 或 JPEG 图片" onChange={(event) => {
                  setActionError(''); setNotice(''); setUncertainUpload(false)
                  const next = event.target.files?.[0]
                  if (!next) { setFile(null); return }
                  try { validateResearchFile(next); setFile(next) }
                  catch (error) { setFile(null); setActionError(error.message); event.target.value = '' }
                }} />
              </label>
              <button className="rs-button rs-primary" type="submit" disabled={!file || locked || uncertainUpload}>{mutation === 'segment' ? '等待服务响应…' : '开始科研分割'}</button>
            </div>
          </div>
          <p className="rs-muted">PNG / JPEG ≤ 10 MB · 原始字节直接上传，不缩放、不压缩 · {file ? `${file.name}（${file.size.toLocaleString()} bytes）` : '尚未选择图片'}</p>
          <div className="rs-facts">
            <div className="rs-fact">模型范围<strong>固定 E3 · seed42</strong><span>无模型切换；实际身份只从服务结果读取</span></div>
            <div className="rs-fact">执行约束<strong>MPS / FP32 · 固定 batch2</strong><span>同一单图仅在 RAM 复制，返回第一份结果；不混入他人影像</span></div>
            <div className="rs-fact">来源核对<strong>checkpoint / manifest SHA</strong><span>未收到结果前不声明模型已加载；不提供 mock 或 LLM 回退</span></div>
          </div>
        </form>
        {mutation === 'segment' ? <p className="rs-muted" role="status">请求已开始，等待实际响应；无进度估算，请勿重复提交。关闭页面不保证服务端取消，之后请刷新历史核对。</p> : null}
        {uncertainUpload ? <p className="rs-warning">请求结果不确定。请先刷新科研历史核对；本页禁止自动重发。若确需重新上传，请核对后重新选择文件。</p> : null}
      </section>

      {actionError ? <div className="rs-error" role="alert">{actionError}</div> : null}
      {notice ? <div className="rs-notice" role="status">{notice}</div> : null}
      {recordLoading ? <p role="status" className="rs-muted">正在读取所选科研记录；上一条像素已清除。</p> : null}

      {result ? <>
        <section className="rs-card" aria-labelledby="rs-result-heading">
          <div className="rs-row">
            <h2 id="rs-result-heading">当前科研记录</h2>
            <span className={`rs-status rs-status-${result.status}`}>{STATUS_LABELS[result.status]}</span>
          </div>
          <p className="rs-record-id">记录 ID：<code>{result.id}</code> · {displayTime(result.createdAt)}</p>
          {result.error ? <p className="rs-error">{result.error.code}：{result.error.message} · 失败证据保留，不补造结果。</p> : null}
          {result.qualityGate ? <div className={result.qualityGate.status === 'PASS' ? 'rs-notice' : 'rs-warning'}>
            <strong>质量门禁：{result.qualityGate.status}{result.qualityGate.status !== 'PASS' ? ' · 需复核' : ' · 不等同医学验收'}</strong><br />{result.qualityGate.reason}
          </div> : <p className="rs-muted">未提供质量门禁；不推定 PASS。</p>}
          <ResearchMeasurements result={result} />
          {result.model ? <>
            <h3>实际模型来源（服务返回）</h3>
            <div className="rs-facts">
              <div className="rs-fact">模型身份<strong>{result.model.experiment} · seed{result.model.seed} · epoch{result.model.checkpointEpoch}</strong><span>{result.model.architectureId} / {result.model.routingMode}</span></div>
              <div className="rs-fact">实际执行<strong>{result.model.device.toUpperCase()} / {result.model.dtype === 'float32' ? 'FP32 (float32)' : result.model.dtype}</strong><span>batch={result.model.inferenceBatchSize} · BFS ≥ {result.model.minRegionPixels} pixels</span></div>
              <div className="rs-fact">单图策略<strong>仅返回第一份结果</strong><code>{result.model.singleImagePolicy}</code></div>
            </div>
            <dl className="rs-hashes">
              <dt>checkpoint SHA-256</dt><dd><code>{result.model.checkpointSha256}</code></dd>
              <dt>bundle manifest SHA-256</dt><dd><code>{result.model.bundleManifestSha256}</code></dd>
              <dt>training source SHA-256</dt><dd><code>{result.model.trainingSourceSha256}</code></dd>
              <dt>training manifest SHA-256</dt><dd><code>{result.model.trainingManifestSha256}</code></dd>
            </dl>
          </> : <p className="rs-warning">无已验证模型来源，不能宣称本条记录推理成功。</p>}
          <dl className="rs-hashes"><dt>源图 SHA-256</dt><dd><code>{result.sourceImageSha256}</code></dd></dl>
        </section>
        <ResearchMaskViewer key={result.id} result={result} sessionKey={sessionKey} />
      </> : <section className="rs-card rs-empty"><h2>原图与真实分割工件</h2><p>上传并收到记录，或从下方私有科研历史选择记录后查看。此处不预置影像或生成示意分割。</p></section>}

      <section className="rs-card" aria-labelledby="rs-association-heading">
        <h2 id="rs-association-heading">分割后 · 可选关联虚构测试档案</h2>
        <p>不绑定也能查看和保留结果。关联不会重新运行模型，也不证明公开影像属于该测试档案；不向其他账号分享。</p>
        {patientsLoading ? <p className="rs-muted" role="status">正在读取服务端批准的虚构测试记录允许列表…</p> : null}
        {patientsLoaded && patients.length === 0 ? <p className="rs-warning">尚未配置获批虚构测试记录，结果可保持未关联</p> : null}
        {patientsError ? <div className="rs-error" role="alert">允许列表读取失败：{patientsError} <button className="rs-button" type="button" disabled={patientsLoading} onClick={refreshPatients}>重新读取允许列表</button></div> : null}
        {result ? <>
          <p className="rs-muted">当前关联：{result.patientId === null ? '未关联' : currentPatient ? currentPatient.label : `虚构测试记录 ID ${result.patientId}（当前允许列表不可选）`}</p>
          {result.status === 'pending' ? <p className="rs-muted">记录尚待完成；请手动刷新历史核对执行状态，再进行关联。</p> : null}
          <div className="rs-controls">
            <label className="rs-patient-choice">允许列表
              <select value={patientChoice} disabled={associationLocked || !patientsLoaded || patients.length === 0} onChange={(event) => setPatientChoice(event.target.value)}>
                <option value="">不关联 / 解绑</option>
                {result.patientId !== null && !currentPatient ? <option value={result.patientId} disabled>当前已关联记录（允许列表外）</option> : null}
                {patients.map((patient) => <option key={patient.id} value={patient.id}>{patient.label}</option>)}
              </select>
            </label>
            <button type="button" className="rs-button rs-primary" disabled={associationLocked || (patientChoice !== '' && !choiceAllowed) || (patientChoice === '' ? result.patientId === null : patientChoice === result.patientId)} onClick={() => associate(patientChoice === '' ? null : patientChoice)}>{mutation === 'associate' ? '等待关联响应…' : '保存关联'}</button>
            <button type="button" className="rs-button" disabled={associationLocked || result.patientId === null} onClick={() => associate(null)}>解绑</button>
          </div>
          <details className="rs-details"><summary>实际关联审计（{result.associationEvents.length} 条）</summary><pre>{JSON.stringify(result.associationEvents, null, 2)}</pre></details>
        </> : <p className="rs-muted">先上传分割或选择历史记录；无需提前选择档案。不创建患者、不搜索普通患者库。</p>}
      </section>

      <section className="rs-card" aria-labelledby="rs-history-heading">
        <div className="rs-row"><h2 id="rs-history-heading">我的独立科研历史</h2><button type="button" className="rs-button" disabled={busy || historyLoading} onClick={refreshHistory}>{historyLoading ? '读取中…' : '刷新科研历史'}</button></div>
        <p className="rs-muted">设计为服务端私有持久保存，含未关联、质量失败和服务失败记录，主动删除前均保留；仅上传者 API 可访问。关联不改变访问权限，不写旧 analyses / reports。此处不以登录或菜单可见替代服务端权限验收。</p>
        {historyError ? <p className="rs-error" role="alert">历史读取失败：{historyError}；未把失败转换为空历史{history.length ? '，下表可能不是最新状态' : ''}。</p> : null}
        {historyLoaded && history.length === 0 && !historyError ? <p className="rs-empty">上次读取时服务端返回空历史；可先上传，不要求绑定档案。请求结果不明确时请再次刷新核对。</p> : null}
        {history.length > 0 ? <div className="rs-table-scroll"><table className="rs-history-table"><thead><tr><th>记录 / 创建时间</th><th>状态与质量门禁</th><th>可选关联</th><th>操作</th></tr></thead><tbody>
          {history.map((snapshot) => <tr key={snapshot.id} className={selectedId === snapshot.id ? 'rs-selected-row' : ''}>
            <td><code>{snapshot.id}</code><br /><span className="rs-muted">{displayTime(snapshot.createdAt)}</span></td>
            <td><span className={`rs-status rs-status-${snapshot.status}`}>{STATUS_LABELS[snapshot.status]}</span><br /><span className="rs-muted">{snapshot.qualityGate ? snapshot.qualityGate.status : snapshot.error ? snapshot.error.code : '未提供质量门禁'}</span></td>
            <td>{snapshot.patientId === null ? '未关联' : patients.find((patient) => patient.id === snapshot.patientId)?.label || '已关联虚构测试记录'}</td>
            <td><div className="rs-controls"><button type="button" className="rs-button" disabled={locked} onClick={() => selectResult(snapshot.id)}>查看</button><button type="button" className="rs-button rs-danger" disabled={locked} onClick={() => deleteResult(snapshot)}>删除</button></div></td>
          </tr>)}
        </tbody></table></div> : null}
      </section>
      {result ? <section className="rs-card"><details className="rs-details"><summary>本条记录的实际结构化元数据（含原始 research JSON 与审计）</summary><pre>{JSON.stringify(result, null, 2)}</pre></details></section> : null}
      <p className="rs-muted">模型/工件异常仅显示错误，不切换模型、随机结果、启发式或 LLM。所有测量仅限 px / px²；前景均分不是校准置信度，无标定不制造毫米值。</p>
    </div>
  )
}

function ResearchMeasurements({ result }) {
  const m = result.measurements
  if (m === null) return <p className="rs-muted">未产生可展示的测量；不补 0、95% 或默认尺寸。</p>
  return <div className="rs-facts rs-measurements">
    <div className="rs-fact">前景像素数<strong>{m.foregroundPixels.toLocaleString()} pixels</strong><span>前景面积 {m.foregroundAreaPx2.toLocaleString()} {result.areaUnit}</span></div>
    <div className="rs-fact">前景像素范围<strong>{m.widthPx === null ? '—' : m.widthPx} × {m.heightPx === null ? '—' : m.heightPx} {result.geometryUnit}</strong><span>不是物理尺寸，也不替代 mask</span></div>
    <div className="rs-fact">前景概率均分<strong>{m.meanForegroundProbability === null ? '未提供（无前景）' : m.meanForegroundProbability.toFixed(3)}</strong><span>未校准，不等于临床置信度</span></div>
    <div className="rs-fact">临床置信度<strong>未提供（null）</strong><span>confidenceCalibrated=false</span></div>
    <div className="rs-fact">物理尺寸 / 间距 / 面积<strong>未标定（null）</strong><span>不提供 mm / mm²</span></div>
  </div>
}
