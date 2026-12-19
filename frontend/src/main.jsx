import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import './index.css';
import { lazy, Suspense } from 'react';

const App = location.pathname.startsWith('/dashboard')
  ? lazy(() => import('./dashboard/Dashboard'))
  : lazy(() => import('./App'));

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <Suspense fallback={null}><App /></Suspense>
  </StrictMode>
);
