'use client'

import { useCallback, useEffect, useState } from 'react'
import { getConfig } from '@/lib/config'

export function useDismissibleWarning(storageKey: string, active: boolean) {
  const [dismissedFor, setDismissedFor] = useState<string | null>(null)
  const [buildId, setBuildId] = useState<string | null>(null)

  useEffect(() => {
    let mounted = true
    getConfig().then(config => {
      if (!mounted) return
      const key = `${storageKey}:${config.version}`
      if (!active) window.localStorage.removeItem(key)
      setBuildId(config.version)
      setDismissedFor(active && window.localStorage.getItem(key) === 'dismissed' ? key : null)
    }).catch(error => {
      console.error('Could not load warning preferences', error)
    })
    return () => { mounted = false }
  }, [active, storageKey])

  const key = `${storageKey}:${buildId}`
  const dismissed = active && dismissedFor === key
  const dismiss = useCallback(() => {
    if (buildId) window.localStorage.setItem(key, 'dismissed')
    setDismissedFor(key)
  }, [buildId, key])


  return { dismissed, dismiss }
}
