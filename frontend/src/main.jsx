import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import './index.css'

// Dev-only: `/?preview` fakes a session and the API (see devPreview.js). Not in production builds.
if (import.meta.env.DEV && new URLSearchParams(location.search).has('preview')) {
  sessionStorage.setItem('preview', '1')
}
if (import.meta.env.DEV && sessionStorage.getItem('preview')) await import('./devPreview')

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
