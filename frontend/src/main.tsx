import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import StandaloneBrain from './components/Brain/StandaloneBrain'

const path = window.location.pathname.replace(/\/+$/, '')
const isBrain = path === '/brain' || path === '/cortex'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {isBrain ? <StandaloneBrain /> : <App />}
  </StrictMode>
)
