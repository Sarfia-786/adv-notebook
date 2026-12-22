'use client'

import { useEffect, useState, useCallback } from 'react'
import { ConnectionError } from '@/lib/types/config'
import { ConnectionErrorOverlay } from '@/components/errors/ConnectionErrorOverlay'
import { getConfig, resetConfig } from '@/lib/config'

interface ConnectionGuardProps {
  children: React.ReactNode
}

async function checkConnection(): Promise<ConnectionError | null> {
  // Reset config cache to force a fresh fetch
  resetConfig()

  try {
    const config = await getConfig()

    // Check if database is offline
    if (config.dbStatus === 'offline') {
      const dbError: ConnectionError = {
        type: 'database-offline',
        details: {
          message: 'Database is offline', // Fallback message, UI will translate
          attemptedUrl: config.apiUrl,
        },
      }
      return dbError
    }
    return null
  } catch (err) {
    // API is unreachable
    const errorMessage = err instanceof Error ? err.message : 'Unknown error'
    const attemptedUrl =
      typeof window !== 'undefined'
        ? `${window.location.origin}/api/config`
        : undefined

    const apiError: ConnectionError = {
      type: 'api-unreachable',
      details: {
        message: 'Unable to connect to API', // Fallback message
        technicalMessage: errorMessage,
        stack: err instanceof Error ? err.stack : undefined,
        attemptedUrl,
      },
    }

    return apiError
  }
}

export function ConnectionGuard({ children }: ConnectionGuardProps) {
  const [error, setError] = useState<ConnectionError | null>(null)
  const [isChecking, setIsChecking] = useState(true)
  const [attempt, setAttempt] = useState(0)
  const retry = useCallback(async () => {
    setIsChecking(true)
    setError(null)
    setAttempt(previous => previous + 1)
  }, [])

  useEffect(() => {
    let active = true
    checkConnection().then(result => {
      if (active) {
        setError(result)
        setIsChecking(false)
      }
    })
    return () => { active = false }
  }, [attempt])

  // Add keyboard shortcut for retry (R key)
  useEffect(() => {
    const handleKeyPress = (e: KeyboardEvent) => {
      if (error && (e.key === 'r' || e.key === 'R')) {
        e.preventDefault()
        void retry()
      }
    }

    window.addEventListener('keydown', handleKeyPress)
    return () => window.removeEventListener('keydown', handleKeyPress)
  }, [error, retry])

  // Show overlay if there's an error
  if (error) {
    return <ConnectionErrorOverlay error={error} onRetry={retry} />
  }

  // Show nothing while checking (prevents flash of content)
  if (isChecking) {
    return null
  }

  // Render children if connection is good
  return <>{children}</>
}
