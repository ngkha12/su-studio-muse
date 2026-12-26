import { StrictMode, lazy, Suspense } from 'react';
import { createRoot } from 'react-dom/client';
import './index.css';

const Dashboard = lazy(() => import('./dashboard/Dashboard'));

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <Suspense fallback={null}>
      <Dashboard />
    </Suspense>
  </StrictMode>,
);
