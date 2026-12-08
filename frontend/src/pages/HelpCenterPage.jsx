

const FAQ_ITEMS = [
  {
    title: '如何开始创建患者档案？',
    content: '进入患者管理页面后点击“新增患者”，填写患者基础信息、就诊信息和病史摘要后提交即可。',
  },
  {
    title: 'AI 影像分析支持哪些类型？',
    content: '当前界面支持 X 射线、CT、MRI、超声和其他医学影像类型，上传后可直接与 AI 进行分析会话。',
  },
  {
    title: '系统公告和消息通知有什么区别？',
    content: '系统公告用于发布平台级信息，消息通知会实时同步公告状态并记录未读数量。',
  },
]

const HELP_RESOURCES = [
  {
    title: '患者协作流程',
    content: '从建档、影像分析、结果确认到报表落库，所有操作都围绕患者维度组织。',
  },
  {
    title: '账号权限说明',
    content: '管理员负责用户和医院科室管理，医生和护士主要使用患者、影像和报表相关能力。',
  },
  {
    title: '异常排查建议',
    content: '如果遇到接口 401 或 WebSocket 断开，先重新登录并确认网关与 metric 服务端口配置正确。',
  },
]

export default function HelpCenterPage() {
  return (
    <div className="page-grid">
      <section className="panel">
        <div className="section-header">
          <div>
            <h2>帮助中心</h2>
            <p>汇总高频问题、平台流程和排障建议。</p>
          </div>
        </div>
        <div className="resource-grid">
          {HELP_RESOURCES.map((item) => (
            <article key={item.title} className="resource-card">
              <h3>{item.title}</h3>
              <p>{item.content}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="panel">
        <div className="section-header">
          <div>
            <h3>常见问题</h3>
            <p>围绕患者、影像、报表和权限管理的核心问题。</p>
          </div>
        </div>
        <div className="faq-list">
          {FAQ_ITEMS.map((item) => (
            <article key={item.title} className="faq-item">
              <h4>{item.title}</h4>
              <p>{item.content}</p>
            </article>
          ))}
        </div>
      </section>
    </div>
  )
}
