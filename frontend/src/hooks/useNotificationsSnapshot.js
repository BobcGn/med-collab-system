import { useEffect, useRef, useState } from 'react'
import {
  getUnreadNotificationCount,
  loadSystemNotifications,
  mergeSystemNotification,
  replaceSystemNotifications,
  systemNotificationEvents,
} from '../lib/systemNotifications'
import { connectNotificationSocket } from '../lib/ws'

const RECONNECT_BASE_DELAY_MS = 1000
const RECONNECT_MAX_DELAY_MS = 30000

export function useNotificationsSnapshot() {
  const [notifications, setNotifications] = useState(loadSystemNotifications())
  const [connectionStatus, setConnectionStatus] = useState('connecting')
  const socketRef = useRef(null)
  const reconnectTimerRef = useRef(null)
  const reconnectAttemptRef = useRef(0)
  const disposedRef = useRef(false)

  useEffect(() => {
    const syncNotifications = () => {
      setNotifications(loadSystemNotifications())
    }

    disposedRef.current = false

    const clearReconnectTimer = () => {
      if (reconnectTimerRef.current) {
        window.clearTimeout(reconnectTimerRef.current)
        reconnectTimerRef.current = null
      }
    }

    const scheduleReconnect = () => {
      if (disposedRef.current) {
        return
      }

      const attempt = reconnectAttemptRef.current
      const delay = Math.min(RECONNECT_BASE_DELAY_MS * (2 ** attempt), RECONNECT_MAX_DELAY_MS)
      reconnectAttemptRef.current = attempt + 1

      clearReconnectTimer()
      reconnectTimerRef.current = window.setTimeout(() => {
        if (!disposedRef.current) {
          open()
        }
      }, delay)
    }

    function open() {
      const socket = connectNotificationSocket()
      socketRef.current = socket
      setConnectionStatus('connecting')

      socket.onopen = () => {
        if (disposedRef.current) {
          socket.close()
          return
        }
        reconnectAttemptRef.current = 0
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
        if (disposedRef.current) {
          return
        }
        setConnectionStatus('disconnected')
        scheduleReconnect()
      }

      socket.onerror = () => {
        if (disposedRef.current) {
          return
        }
        setConnectionStatus('error')
      }
    }

    open()
    window.addEventListener(systemNotificationEvents.update, syncNotifications)

    return () => {
      disposedRef.current = true
      clearReconnectTimer()
      window.removeEventListener(systemNotificationEvents.update, syncNotifications)
      if (socketRef.current) {
        socketRef.current.close()
      }
    }
  }, [])

  return {
    notifications,
    connectionStatus,
    unreadCount: getUnreadNotificationCount(),
    socketRef,
  }
}
