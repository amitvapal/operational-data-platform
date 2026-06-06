import { useEffect, useState } from 'react'

// 'unknown' until the first probe lands; then 'ok' (green) or 'down' (red).
export default function App() {
  const [status, setStatus] = useState('unknown')

  useEffect(() => {
    let cancelled = false
    fetch('/api/health')
      .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
      .then((body) => {
        if (!cancelled) setStatus(body?.status === 'ok' ? 'ok' : 'down')
      })
      .catch(() => {
        if (!cancelled) setStatus('down')
      })
    return () => {
      cancelled = true
    }
  }, [])

  const color =
    status === 'ok' ? '#22c55e' : status === 'down' ? '#ef4444' : '#9ca3af'

  return (
    <main style={{ fontFamily: 'system-ui, sans-serif', padding: '2rem' }}>
      <h1 style={{ margin: 0 }}>Operational Data Platform</h1>
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: '0.5rem',
          marginTop: '1rem',
          fontSize: '0.9rem',
          color: '#374151',
        }}
      >
        <span
          aria-label={`api ${status}`}
          style={{
            width: 10,
            height: 10,
            borderRadius: '50%',
            background: color,
            display: 'inline-block',
          }}
        />
        <span>API: {status}</span>
      </div>
    </main>
  )
}
