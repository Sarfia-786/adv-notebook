'use client'

import React, { useSyncExternalStore } from 'react'
import '@/lib/i18n'
import { LanguageLoadingOverlay } from '@/components/common/LanguageLoadingOverlay'

const subscribeToHydration = () => () => {}

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const mounted = useSyncExternalStore(subscribeToHydration, () => true, () => false)

  // Avoid hydration mismatch by waiting for mount
  if (!mounted) {
    return <div style={{ visibility: 'hidden' }}>{children}</div>
  }

  return (
    <>
      <LanguageLoadingOverlay />
      {children}
    </>
  )
}
