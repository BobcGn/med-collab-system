import { useEffect, useRef, useState } from 'react'
import {
  getUnreadNotificationCount,
  loadSystemNotifications,
  mergeSystemNotification,
  replaceSystemNotifications,
  systemNotificationEvents,
} from '../lib/systemNotifications'
import { connectNotificationSocket } from '../lib/ws'

export function useNotificationsSnapshot() {
  const [notifications, setNotifications] = useState(loadSystemNotifications())
  const [connectionStatus, setConnectionStatus] = useState('connecting')
  const socketRef = useRef(null)

  useEffect(() => {
    const syncNotifications = () => {
      setNotifications(loadSystemNotifications())
    }

    const socket = connectNotificationSocket()
    socketRef.current = socket
    setConnectionStatus('connecting')

    socket.onopen = () => {
      setConnectionStatus('connected')
    }

    socket.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data)
        if (payload.type === 'snapshot') {
          setNotifications(replaceSystemNotifications(payload.notifications || []))
        } else if (payload.notification) {
          // 处理所有含 notification 的消息类型（announcement, patient_registration 等）
          setNotifications(mergeSystemNotification(payload.notification))
        }
      } catch (_error) {
        setConnectionStatus('error')
      }
    }

    socket.onclose = () => {
      setConnectionStatus('disconnected')
    }

    socket.onerror = () => {
      setConnectionStatus('error')
    }

    window.addEventListener(systemNotificationEvents.update, syncNotifications)

    return () => {
      window.removeEventListener(systemNotificationEvents.update, syncNotifications)
      socket.close()
    }
  }, [])

  return {
    notifications,
    connectionStatus,
    unreadCount: getUnreadNotificationCount(),
    socketRef,
  }
}
