import { useCallback, useEffect, useState } from 'react';
import { ChartNoAxesCombined, Clapperboard, FolderKanban, Settings, Sparkles, X } from 'lucide-react';
import { api } from './api';
import MuseTab from './components/MuseTab';
import AssetsTab from './components/AssetsTab';
import SettingsTab from './components/SettingsTab';
import StudioTab from './components/StudioTab';

const TABS = [
  { id: 'studio', label: 'Phòng Dựng Video', icon: Clapperboard },
  { id: 'muse', label: 'Muse AI', icon: Sparkles },
  { id: 'assets', label: 'Kho Tài Nguyên', icon: FolderKanban },
  { id: 'settings', label: 'Cài Đặt & Kết Nối', icon: Settings },
];

export default function App() {
  const [activeTab, setActiveTab] = useState('studio');
  const [health, setHealth] = useState(null);
  const [voices, setVoices] = useState([]);
  const [inventory, setInventory] = useState(null);
  const [outputs, setOutputs] = useState([]);
  const [toast, setToast] = useState(null);

  const showToast = useCallback((message, type = 'success') => {
    setToast({ message, type, id: Date.now() });
  }, []);

  useEffect(() => {
    if (!toast) return undefined;
    const t = setTimeout(() => setToast(null), 4500);
    return () => clearTimeout(t);
  }, [toast]);

  const refreshHealth = useCallback(async () => {
    try {
      const h = await api.health();
      setHealth(h);
    } catch {
      // Bỏ qua khi server chưa sẵn sàng
    }
  }, []);

  const refreshInventory = useCallback(async () => {
    try {
      const inv = await api.assets();
      setInventory(inv);
    } catch {
      // Bỏ qua lỗi tạm thời
    }
  }, []);

  const refreshOutputs = useCallback(async () => {
    try {
      const out = await api.outputs();
      setOutputs(out.outputs || []);
    } catch {
      // Bỏ qua lỗi tạm thời
    }
  }, []);

  useEffect(() => {
    refreshHealth();
    refreshInventory();
    refreshOutputs();
    api
      .voices()
      .then((res) => setVoices(res.voices || []))
      .catch(() => {});
  }, [refreshHealth, refreshInventory, refreshOutputs]);

  return (
    <div className="min-h-screen bg-[#09090B] text-[#F4F4F5] flex flex-col">
      {/* Thanh điều hướng Broadcast Studio */}
      <header className="sticky top-0 z-30 border-b border-white/[0.08] bg-[#09090B]/90 backdrop-blur-md">
        <div className="max-w-[1440px] mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-[#C4F82A] text-[#09090B] flex items-center justify-center font-display font-bold text-lg shadow-sm">
              S
            </div>
            <div>
              <div className="font-display font-bold text-base tracking-tight text-white flex items-center gap-2">
                Su Studio
                <span className="hidden sm:inline text-[10px] font-mono px-2 py-0.5 rounded-md bg-white/[0.06] text-zinc-300 border border-white/[0.08]">
                  9:16
                </span>
              </div>
              <p className="text-[11px] text-zinc-500 hidden sm:block">
                Dựng video dọc · 5 định dạng
              </p>
            </div>
          </div>

          <nav className="flex items-center gap-1.5 bg-[#121217] p-1 rounded-xl border border-white/[0.08]">
            {TABS.map((tab) => {
              const Icon = tab.icon;
              const isActive = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  aria-label={tab.label}
                  onClick={() => setActiveTab(tab.id)}
                  className={`inline-flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
                    isActive
                      ? 'bg-[#C4F82A] text-[#09090B]'
                      : 'text-zinc-400 hover:text-white hover:bg-white/[0.05]'
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  <span className="hidden md:inline">{tab.label}</span>
                </button>
              );
            })}
          </nav>

          <a href="/dashboard" target="_blank" rel="noopener" aria-label="Dashboard"
            className="inline-flex items-center gap-2 text-xs font-semibold border border-white/15 text-[#C4F82A] rounded-lg p-2 hover:bg-white/10">
            <ChartNoAxesCombined size={16}/><span className="hidden sm:block">Dashboard</span>
          </a>
        </div>
      </header>

      {/* Cảnh báo nếu máy đang chạy tiến trình server bản cũ */}
      {health && health.version !== '3.0.0' && (
        <div className="bg-amber-500/15 border-b border-amber-400/30 px-4 py-2 text-center text-xs text-amber-200">
          Phát hiện máy chủ đang chạy phiên bản cũ trong bộ nhớ. Hãy tắt và chạy lại{' '}
          <code className="font-mono px-1.5 py-0.5 rounded bg-black/40 text-[#C4F82A]">./start.sh</code>{' '}
          để áp dụng đầy đủ bản nâng cấp Su Studio v3.0!
        </div>
      )}

      {/* Khu vực nội dung chính */}
      <main className="flex-1 max-w-[1440px] w-full mx-auto px-4 sm:px-6 py-6">
        {activeTab === 'studio' && (
          <StudioTab
            voices={voices}
            inventory={inventory}
            outputs={outputs}
            onRefreshOutputs={refreshOutputs}
            onToast={showToast}
          />
        )}
        <div hidden={activeTab !== 'muse'}>
          <MuseTab inventory={inventory} health={health} onDone={refreshOutputs} onRefreshHealth={refreshHealth} />
        </div>
        {activeTab === 'assets' && (
          <AssetsTab
            inventory={inventory}
            onRefresh={refreshInventory}
            onToast={showToast}
          />
        )}
        {activeTab === 'settings' && (
          <SettingsTab
            health={health}
            onRefreshHealth={refreshHealth}
            onToast={showToast}
          />
        )}
      </main>

      {/* Thông báo Toast góc dưới */}
      {toast && (
        <div className="fixed bottom-5 right-5 z-50 max-w-sm rounded-xl border px-4 py-3 shadow-2xl flex items-start gap-3 bg-[#18181F] border-white/[0.12]">
          <div
            className={`w-2 h-2 rounded-full mt-1.5 shrink-0 ${
              toast.type === 'error' ? 'bg-rose-400' : 'bg-[#C4F82A]'
            }`}
          />
          <div className="text-xs text-zinc-100 leading-relaxed flex-1">{toast.message}</div>
          <button
            type="button"
            onClick={() => setToast(null)}
            className="text-zinc-500 hover:text-white"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}
    </div>
  );
}
