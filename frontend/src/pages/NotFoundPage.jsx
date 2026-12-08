import { useRouter } from '../lib/routeContext'

export default function NotFoundPage() {
  const { navigate } = useRouter()

  return (
    <section className="panel">
      <div className="section-header">
        <div>
          <h2>页面不存在</h2>
          <p>当前地址没有对应的 React 页面，请返回工作台继续操作。</p>
        </div>
      </div>
      <div className="field-actions">
        <button type="button" className="button button-primary" onClick={() => navigate('/dashboard')}>
          返回工作台
        </button>
      </div>
    </section>
  )
}
