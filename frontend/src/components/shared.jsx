import { Modal as AntModal } from 'antd'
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
      forceRender
      mask={{ closable: true }}
    >
      {children}
    </AntModal>
  )
}

