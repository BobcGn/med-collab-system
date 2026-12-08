import { Alert, Empty, Modal as AntModal, Spin } from 'antd'
import { useRouter } from '../lib/routeContext'

export function AppLink({ to, className = '', children, ...props }) {
  const { navigate } = useRouter()

  return (
    <a
      href={to}
      className={className}
      onClick={(event) => {
        if (
          event.defaultPrevented ||
          event.button !== 0 ||
          event.metaKey ||
          event.ctrlKey ||
          event.shiftKey ||
          event.altKey
        ) {
          return
        }

        event.preventDefault()
        navigate(to)
      }}
      {...props}
    >
      {children}
    </a>
  )
}

export function Modal({ open, title, children, onClose, wide = false, footer }) {
  return (
    <AntModal
      open={open}
      title={title}
      onCancel={onClose}
      footer={footer}
      width={wide ? 900 : 560}
      destroyOnHidden
      maskClosable
    >
      {children}
    </AntModal>
  )
}

export function LoadingBlock({ label = '加载中...' }) {
  return (
    <div className="state-block">
      <Spin tip={label} />
    </div>
  )
}

export function ErrorBlock({ message }) {
  return <Alert className="state-block" type="error" showIcon message={message} />
}

export function EmptyBlock({ title, hint }) {
  return <Empty className="state-block" description={title || hint || '暂无数据'} />
}

export function PaginationBar({ page, totalPages, total, onPageChange }) {
  return (
    <div className="pagination-bar">
      <button type="button" className="button button-secondary" onClick={() => onPageChange(page - 1)} disabled={page <= 0}>
        上一页
      </button>
      <span>第 {page + 1} / {Math.max(totalPages, 1)} 页</span>
      <span>共 {total} 条</span>
      <button
        type="button"
        className="button button-secondary"
        onClick={() => onPageChange(page + 1)}
        disabled={page >= totalPages - 1}
      >
        下一页
      </button>
    </div>
  )
}

export function ProfileField({ label, value }) {
  return (
    <div className="profile-field">
      <span>{label}</span>
      <strong>{value || '-'}</strong>
    </div>
  )
}
