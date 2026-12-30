import { useEffect } from 'react'

import type { Theme } from '../types/api'

const KEY = 'aihub-theme'

function apply(theme: Theme) {
  const dark = theme === 'dark' || (theme === 'system' && matchMedia('(prefers-color-scheme: dark)').matches)
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
}

/** Aplica o último tema usado antes de a primeira tela aparecer. */
export function applySavedTheme() {
  const saved = localStorage.getItem(KEY)
  apply(saved === 'light' || saved === 'dark' ? saved : 'system')
}

export function useTheme(theme: Theme | undefined) {
  useEffect(() => {
    if (!theme) return
    localStorage.setItem(KEY, theme)
    apply(theme)
    if (theme !== 'system') return
    const media = matchMedia('(prefers-color-scheme: dark)')
    const update = () => apply('system')
    media.addEventListener('change', update)
    return () => media.removeEventListener('change', update)
  }, [theme])
}
