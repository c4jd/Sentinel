import { useState, useEffect, useRef, type ChangeEvent } from 'react';
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip as RechartsTooltip, ResponsiveContainer,
  PieChart, Pie, Cell, Legend
} from 'recharts';
import './App.css';

interface TelemetryData {
  time: string;
  active_connections: number;
  latency_ms: number;
  close_wait_sockets: number;
  time_wait_sockets: number;
}

interface LogEvent {
  id: string | number;
  time: string;
  level: 'INFO' | 'WARN' | 'CRITICAL';
  message: string;
}

interface TelemetryResponse {
  time?: string;
  active_connections: number;
  latency_ms: number;
  close_wait_sockets: number;
  time_wait_sockets: number;
  events?: LogEvent[];
}

interface MetricCardProps {
  label: string;
  value: number | string;
  isWarning?: boolean;
  isCritical?: boolean;
}

type SignalPolicy = 'SIGTERM_THEN_SIGKILL' | 'SIGKILL_IMMEDIATE';
type PortFilterMode = 'ALL' | 'INCLUDE' | 'EXCLUDE';
type PolicyPreset = 'strict' | 'balanced' | 'lenient';
type LogFilter = 'ALL' | 'WARN' | 'CRITICAL';
type ConnectionStatus = 'connecting' | 'connected' | 'disconnected' | 'paused';
type NavTab = 'overview' | 'latency' | 'sockets' | 'logs' | 'configuration' | 'settings';

interface SentinelConfig {
  
  latencyWarnMs: number;
  latencyCritMs: number;
  closeWaitThreshold: number;
  timeWaitThreshold: number;
  activeConnThreshold: number;
  debounceCount: number;

  
  autoSigkill: boolean;
  dryRunMode: boolean;
  signalPolicy: SignalPolicy;
  escalationGraceSec: number;
  cooldownSec: number;
  protectedProcesses: string;

  
  socketSource: string;
  pollIntervalMs: number;
  interfaceScope: string;
  monitorIpv6: boolean;
  monitorUdp: boolean;
  portFilterMode: PortFilterMode;
  portList: string;
  ipIgnoreList: string;
}

interface AppSettings {
  apiBaseUrl: string;
  isPaused: boolean;
  maxHistoryPoints: number;
  maxLogEntries: number;
  showChartGrid: boolean;
  smoothChartLine: boolean;
  use24HourTime: boolean;
  logFilter: LogFilter;
}

const STORAGE_KEYS = {
  config: 'sentinel_config',
  settings: 'sentinel_settings',
};

const PRESETS: Record<PolicyPreset, SentinelConfig> = {
  strict: {
    latencyWarnMs: 35,
    latencyCritMs: 90,
    closeWaitThreshold: 10,
    timeWaitThreshold: 75,
    activeConnThreshold: 400,
    debounceCount: 1,
    autoSigkill: true,
    dryRunMode: false,
    signalPolicy: 'SIGKILL_IMMEDIATE',
    escalationGraceSec: 5,
    cooldownSec: 10,
    protectedProcesses: 'systemd, sshd, postgres, dockerd',
    socketSource: '/proc/net/tcp',
    pollIntervalMs: 1000,
    interfaceScope: 'eth0',
    monitorIpv6: true,
    monitorUdp: true,
    portFilterMode: 'INCLUDE',
    portList: '80, 443, 5432, 8080',
    ipIgnoreList: '127.0.0.1/8',
  },
  balanced: {
    latencyWarnMs: 50,
    latencyCritMs: 120,
    closeWaitThreshold: 15,
    timeWaitThreshold: 95,
    activeConnThreshold: 500,
    debounceCount: 2,
    autoSigkill: true,
    dryRunMode: false,
    signalPolicy: 'SIGTERM_THEN_SIGKILL',
    escalationGraceSec: 10,
    cooldownSec: 15,
    protectedProcesses: 'systemd, sshd, postgres, dockerd',
    socketSource: '/proc/net/tcp',
    pollIntervalMs: 2000,
    interfaceScope: 'all',
    monitorIpv6: true,
    monitorUdp: false,
    portFilterMode: 'ALL',
    portList: '80, 443, 8080',
    ipIgnoreList: '127.0.0.1/8, 10.0.0.1',
  },
  lenient: {
    latencyWarnMs: 85,
    latencyCritMs: 140,
    closeWaitThreshold: 18,
    timeWaitThreshold: 110,
    activeConnThreshold: 560,
    debounceCount: 3,
    autoSigkill: false,
    dryRunMode: true,
    signalPolicy: 'SIGTERM_THEN_SIGKILL',
    escalationGraceSec: 30,
    cooldownSec: 30,
    protectedProcesses: 'systemd, sshd, postgres, dockerd, node, python3',
    socketSource: '/proc/net/tcp',
    pollIntervalMs: 3000,
    interfaceScope: 'all',
    monitorIpv6: false,
    monitorUdp: false,
    portFilterMode: 'EXCLUDE',
    portList: '22, 53, 9090',
    ipIgnoreList: '127.0.0.1/8, 10.0.0.0/8',
  },
};

const DEFAULT_CONFIG: SentinelConfig = PRESETS.balanced;

const DEFAULT_API_BASE_URL =
  typeof window !== 'undefined' && window.location.hostname
    ? `${window.location.protocol}//${window.location.hostname}:8000/api`
    : 'http://localhost:8000/api';

const DEFAULT_SETTINGS: AppSettings = {
  apiBaseUrl: DEFAULT_API_BASE_URL,
  isPaused: false,
  maxHistoryPoints: 20,
  maxLogEntries: 50,
  showChartGrid: true,
  smoothChartLine: true,
  use24HourTime: true,
  logFilter: 'ALL',
};

function loadSaved<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw ? { ...fallback, ...JSON.parse(raw) } : fallback;
  } catch {
    return fallback;
  }
}

function formatTime(date: Date, use24Hour: boolean): string {
  return date.toLocaleTimeString([], {
    hour12: !use24Hour,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

function normalizeBaseUrl(url: string): string {
  return url.trim().replace(/\/+$/, '');
}

function MetricCard({ label, value, isWarning, isCritical }: MetricCardProps) {
  let valueClass = 'value';
  if (isCritical) valueClass += ' critical';
  else if (isWarning) valueClass += ' warning';

  return (
    <div className="card">
      <div className="label">{label}</div>
      <div className={valueClass}>{value}</div>
    </div>
  );
}

export default function App() {
  const [activeTab, setActiveTab] = useState<NavTab>('overview');
  const [history, setHistory] = useState<TelemetryData[]>([]);
  const [logs, setLogs] = useState<LogEvent[]>([]);
  const [connectionStatus, setConnectionStatus] = useState<ConnectionStatus>('connecting');
  const [connectionError, setConnectionError] = useState<string | null>(null);

  const [appliedConfig, setAppliedConfig] = useState<SentinelConfig>(() =>
    loadSaved(STORAGE_KEYS.config, DEFAULT_CONFIG)
  );
  const [draftConfig, setDraftConfig] = useState<SentinelConfig>(() =>
    loadSaved(STORAGE_KEYS.config, DEFAULT_CONFIG)
  );
  const [configNotice, setConfigNotice] = useState<{ text: string; isError?: boolean } | null>(null);

  const [settings, setSettings] = useState<AppSettings>(() =>
    loadSaved(STORAGE_KEYS.settings, DEFAULT_SETTINGS)
  );

  const settingsRef = useRef(settings);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEYS.config, JSON.stringify(appliedConfig));
    } catch {
      // Ignore storage errors (e.g. private browsing / quota limits)
    }
  }, [appliedConfig]);

  useEffect(() => {
    settingsRef.current = settings;
    try {
      localStorage.setItem(STORAGE_KEYS.settings, JSON.stringify(settings));
    } catch {
      // Ignore storage errors (e.g. private browsing / quota limits)
    }
  }, [settings]);

  useEffect(() => {
    if (settings.isPaused) {
      return;
    }

    const baseUrl = normalizeBaseUrl(settings.apiBaseUrl);
    if (!baseUrl) {
      return;
    }

    let isMounted = true;
    let activeController: AbortController | null = null;

    const collectTelemetry = async () => {
      activeController?.abort();
      const controller = new AbortController();
      activeController = controller;

      try {
        const response = await fetch(`${baseUrl}/telemetry`, {
          method: 'GET',
          headers: { Accept: 'application/json' },
          signal: controller.signal,
        });

        if (!response.ok) {
          throw new Error(`HTTP ${response.status} ${response.statusText}`);
        }

        const data: TelemetryResponse = await response.json();
        if (!isMounted) return;

        const ui = settingsRef.current;
        const timestamp = data.time || formatTime(new Date(), ui.use24HourTime);

        const newPoint: TelemetryData = {
          time: timestamp,
          active_connections: Number(data.active_connections),
          latency_ms: Number(data.latency_ms),
          close_wait_sockets: Number(data.close_wait_sockets),
          time_wait_sockets: Number(data.time_wait_sockets),
        };

        setHistory((prev) => {
          const updated = [...prev, newPoint];
          const limit = Math.max(5, ui.maxHistoryPoints);
          return updated.length > limit ? updated.slice(-limit) : updated;
        });

        if (Array.isArray(data.events) && data.events.length > 0) {
          const logLimit = Math.max(10, ui.maxLogEntries);
          setLogs((prev) => {
            const seen = new Set(prev.map((item) => item.id));
            const incoming = data.events!.filter((ev) => !seen.has(ev.id));
            if (incoming.length === 0) return prev;
            return [...incoming, ...prev].slice(0, logLimit);
          });
        }

        setConnectionStatus('connected');
        setConnectionError(null);
      } catch (err) {
        if (!isMounted || (err instanceof DOMException && err.name === 'AbortError')) {
          return;
        }
        const message = err instanceof Error ? err.message : 'Unable to reach collector';
        setConnectionStatus('disconnected');
        setConnectionError(`Collector unreachable at ${baseUrl}/telemetry (${message})`);
      }
    };

    collectTelemetry();

    const safeInterval = Math.max(500, appliedConfig.pollIntervalMs);
    const interval = setInterval(collectTelemetry, safeInterval);

    return () => {
      isMounted = false;
      activeController?.abort();
      clearInterval(interval);
    };
  }, [appliedConfig.pollIntervalMs, settings.apiBaseUrl, settings.isPaused]);

  const hasUnsavedChanges = JSON.stringify(draftConfig) !== JSON.stringify(appliedConfig);
  const activePreset: PolicyPreset | null =
  (['strict', 'balanced', 'lenient'] as PolicyPreset[]).find((preset) =>
    (Object.keys(PRESETS[preset]) as (keyof SentinelConfig)[]).every(
      (key) => draftConfig[key] === PRESETS[preset][key]
    )
  ) ?? null;

  const visibleLogs = logs.filter((log) => {
    if (settings.logFilter === 'ALL') return true;
    if (settings.logFilter === 'WARN') return log.level === 'WARN' || log.level === 'CRITICAL';
    return log.level === 'CRITICAL';
  });

  const latest = history[history.length - 1];
  const hasTelemetry = latest !== undefined;

  const socketData = hasTelemetry
    ? [
        { name: 'TIME_WAIT', value: latest.time_wait_sockets, color: '#d29922' },
        { name: 'CLOSE_WAIT', value: latest.close_wait_sockets, color: '#f85149' },
      ]
    : [];

  const monitorNavItems: { id: NavTab; label: string; badge?: string | number }[] = [
    { id: 'overview', label: '> Overview' },
    { id: 'latency', label: '> Latency' },
    { id: 'sockets', label: '> Sockets' },
    { id: 'logs', label: '> Sys Events', badge: visibleLogs.length },
  ];

  const systemNavItems: { id: NavTab; label: string; badge?: string }[] = [
    { id: 'configuration', label: '> Configuration', badge: hasUnsavedChanges ? 'UNSAVED' : undefined },
    { id: 'settings', label: '> Settings' },
  ];

  const updateDraft = <K extends keyof SentinelConfig>(key: K, value: SentinelConfig[K]) => {
    setDraftConfig((prev) => ({ ...prev, [key]: value }));
    setConfigNotice(null);
  };

  const handleApplyConfig = async () => {
    setAppliedConfig(draftConfig);
    const baseUrl = normalizeBaseUrl(settings.apiBaseUrl);

    if (!baseUrl) {
      setConfigNotice({ text: 'Saved locally. Set an API Base URL in Settings to sync with a collector.' });
      return;
    }

    try {
      const response = await fetch(`${baseUrl}/config`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(draftConfig),
      });

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }

      setConfigNotice({ text: `Configuration synced to ${baseUrl}/config.` });
    } catch (err) {
      const detail = err instanceof Error ? err.message : 'Request failed';
      setConfigNotice({
        text: `Saved locally, but could not push to ${baseUrl}/config (${detail}).`,
        isError: true,
      });
    }
  };

  const handleDiscardConfig = () => {
    setDraftConfig(appliedConfig);
    setConfigNotice({ text: 'Draft changes discarded.' });
  };

  const handleApplyPreset = (preset: PolicyPreset) => {
    setDraftConfig(PRESETS[preset]);
    setConfigNotice({ text: `Loaded "${preset.toUpperCase()}" profile into draft. Click Apply to activate.` });
  };

  const handleExportJson = () => {
    const blob = new Blob([JSON.stringify(draftConfig, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'sentinel.config.json';
    link.click();
    URL.revokeObjectURL(url);
    setConfigNotice({ text: 'Exported sentinel.config.json.' });
  };

  const handleImportJson = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    const reader = new FileReader();
    reader.onload = () => {
      try {
        const parsed = JSON.parse(String(reader.result));
        if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
          throw new Error('Invalid config format');
        }
        const merged: SentinelConfig = { ...DEFAULT_CONFIG, ...parsed };
        setDraftConfig(merged);
        setConfigNotice({ text: `Imported ${file.name} into draft. Review and click Apply.` });
      } catch {
        setConfigNotice({ text: 'Import failed: invalid JSON configuration file.', isError: true });
      }
    };
    reader.readAsText(file);
    e.target.value = '';
  };

  const handleClearLogs = () => {
    setLogs([]);
  };

  const handleClearHistory = () => {
    setHistory([]);
  };

  const handleResetDefaults = () => {
    try {
      localStorage.removeItem(STORAGE_KEYS.config);
      localStorage.removeItem(STORAGE_KEYS.settings);
    } catch {
      // Ignore storage errors (e.g. private browsing / quota limits)
    }
    setAppliedConfig(DEFAULT_CONFIG);
    setDraftConfig(DEFAULT_CONFIG);
    setSettings(DEFAULT_SETTINGS);
    setHistory([]);
    setLogs([]);
    setConfigNotice(null);
  };

  const activeProtocols = [
    'TCP4',
    appliedConfig.monitorIpv6 ? 'TCP6' : null,
    appliedConfig.monitorUdp ? 'UDP' : null,
  ].filter(Boolean).join(' + ');

  const effectiveConnectionStatus: ConnectionStatus = settings.isPaused
    ? 'paused'
    : !normalizeBaseUrl(settings.apiBaseUrl)
      ? 'disconnected'
      : connectionStatus;

  const effectiveConnectionError =
    !settings.isPaused && !normalizeBaseUrl(settings.apiBaseUrl)
      ? 'No Telemetry API Base URL configured in Settings.'
      : connectionError;

  const statusLabel: Record<ConnectionStatus, string> = {
    connected: appliedConfig.dryRunMode ? 'MODE: DRY-RUN' : 'COLLECTOR: ONLINE',
    connecting: 'COLLECTOR: CONNECTING',
    disconnected: 'COLLECTOR: OFFLINE',
    paused: 'POLLING: PAUSED',
  };

  const statusDotClass =
    effectiveConnectionStatus === 'disconnected'
      ? 'disconnected'
      : effectiveConnectionStatus === 'paused' || effectiveConnectionStatus === 'connecting'
        ? 'paused'
        : appliedConfig.dryRunMode
          ? 'dryrun'
          : '';

  return (
    <div className="app-layout">
      <aside className="sidebar">
        <div className="sidebar-brand">
          <h2>Sentinel</h2>
          <span>{appliedConfig.socketSource}</span>
        </div>

        <nav className="nav-list">
          {monitorNavItems.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`nav-item ${activeTab === item.id ? 'active' : ''}`}
              onClick={() => setActiveTab(item.id)}
            >
              <span>{item.label}</span>
              {item.badge !== undefined && (
                <span className="nav-badge">{item.badge}</span>
              )}
            </button>
          ))}

          <div className="nav-divider" />

          {systemNavItems.map((item) => (
            <button
              key={item.id}
              type="button"
              className={`nav-item ${activeTab === item.id ? 'active' : ''}`}
              onClick={() => setActiveTab(item.id)}
            >
              <span>{item.label}</span>
              {item.badge !== undefined && (
                <span className="nav-badge warn">{item.badge}</span>
              )}
            </button>
          ))}
        </nav>

        <div className="sidebar-footer">
          <div className="footer-status">
            <span className={`status-dot ${statusDotClass}`} />
            <span>{statusLabel[effectiveConnectionStatus]}</span>
          </div>
          <span className="footer-meta">{activeProtocols} | {appliedConfig.interfaceScope}</span>
        </div>
      </aside>

      <div className="dashboard-container">
        <header className="header">
          <h1>Sentinel</h1>
          <p>Live Node Diagnostics & Socket Inspection</p>
        </header>

        {effectiveConnectionError && !settings.isPaused && (
          <div className="config-notice error stream-alert">
            {effectiveConnectionError}
          </div>
        )}

        {(activeTab === 'overview' || activeTab === 'latency' || activeTab === 'sockets') && (
          <main className="grid">
            <MetricCard
              label="Active Connections"
              value={hasTelemetry ? latest.active_connections : '--'}
              isWarning={hasTelemetry && latest.active_connections > appliedConfig.activeConnThreshold * 0.85}
              isCritical={hasTelemetry && latest.active_connections > appliedConfig.activeConnThreshold}
            />
            <MetricCard
              label="RTT Latency"
              value={hasTelemetry ? `${latest.latency_ms}ms` : '--'}
              isWarning={hasTelemetry && latest.latency_ms > appliedConfig.latencyWarnMs}
              isCritical={hasTelemetry && latest.latency_ms > appliedConfig.latencyCritMs}
            />
            <MetricCard
              label="CLOSE_WAIT (Leak Risk)"
              value={hasTelemetry ? latest.close_wait_sockets : '--'}
              isCritical={hasTelemetry && latest.close_wait_sockets > appliedConfig.closeWaitThreshold}
            />
            <MetricCard
              label="TIME_WAIT (Saturation)"
              value={hasTelemetry ? latest.time_wait_sockets : '--'}
              isWarning={hasTelemetry && latest.time_wait_sockets > appliedConfig.timeWaitThreshold * 0.85}
              isCritical={hasTelemetry && latest.time_wait_sockets > appliedConfig.timeWaitThreshold}
            />
          </main>
        )}

        {(activeTab === 'overview' || activeTab === 'latency' || activeTab === 'sockets') && (
          <div className={`charts-grid ${activeTab !== 'overview' ? 'single-col' : ''}`}>
            {(activeTab === 'overview' || activeTab === 'latency') && (
              <div className="graph-container">
                <h2 className="graph-title">Network Latency Trend</h2>
                <div className="graph-wrapper">
                  {history.length === 0 ? (
                    <div className="chart-empty">Waiting for live telemetry data...</div>
                  ) : (
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart data={history} margin={{ top: 10, right: 30, left: 0, bottom: 0 }}>
                        {settings.showChartGrid && (
                          <CartesianGrid strokeDasharray="3 3" stroke="#30363d" />
                        )}
                        <XAxis dataKey="time" stroke="#8b949e" fontSize={12} />
                        <YAxis stroke="#8b949e" fontSize={12} />
                        <RechartsTooltip contentStyle={{ backgroundColor: '#161b22', borderColor: '#30363d', color: '#c9d1d9' }} />
                        <Line
                          type={settings.smoothChartLine ? 'monotone' : 'linear'}
                          name="Latency (ms)"
                          dataKey="latency_ms"
                          stroke="#0b5705"
                          strokeWidth={2}
                          dot={false}
                          isAnimationActive={false}
                        />
                      </LineChart>
                    </ResponsiveContainer>
                  )}
                </div>
              </div>
            )}

            {(activeTab === 'overview' || activeTab === 'sockets') && (
              <div className="graph-container">
                <h2 className="graph-title">Current Socket States</h2>
                <div className="graph-wrapper">
                  {!hasTelemetry ? (
                    <div className="chart-empty">Waiting for live socket states...</div>
                  ) : (
                    <ResponsiveContainer width="100%" height="100%">
                      <PieChart>
                        <Pie
                          data={socketData} cx="50%" cy="50%" innerRadius={60} outerRadius={90} paddingAngle={5}
                          dataKey="value" stroke="none" isAnimationActive={false}
                        >
                          {socketData.map((entry, index) => (
                            <Cell key={`cell-${index}`} fill={entry.color} />
                          ))}
                        </Pie>
                        <RechartsTooltip contentStyle={{ backgroundColor: '#161b22', borderColor: '#30363d', color: '#c9d1d9' }} itemStyle={{ color: '#c9d1d9' }} />
                        <Legend verticalAlign="bottom" height={36} iconType="circle" />
                      </PieChart>
                    </ResponsiveContainer>
                  )}
                </div>
              </div>
            )}
          </div>
        )}

        {(activeTab === 'overview' || activeTab === 'logs') && (
          <div className="log-container">
            <div className="panel-header-row log-header">
              <h2 className="graph-title">Dispatch & Sys Events</h2>
              {settings.logFilter !== 'ALL' && (
                <span className="sync-pill staged">FILTER: {settings.logFilter}+</span>
              )}
            </div>
            <div className={`log-window ${activeTab === 'logs' ? 'expanded' : ''}`}>
              {visibleLogs.length === 0 ? (
                <div className="log-empty">
                  {logs.length === 0
                    ? 'No events received from collector yet.'
                    : `No events matching filter (${settings.logFilter}).`}
                </div>
              ) : (
                visibleLogs.map((log) => (
                  <div key={log.id} className={`log-entry ${log.level.toLowerCase()}`}>
                    <span className="log-time">[{log.time}]</span>
                    <span className="log-level">[{log.level}]</span>
                    <span className="log-message">{log.message}</span>
                  </div>
                ))
              )}
            </div>
          </div>
        )}

        {activeTab === 'configuration' && (
          <div className="config-workspace">
            <div className="config-toolbar">
              <div className="preset-group">
                <span className="toolbar-label">POLICY PRESETS:</span>
                <button
                  type="button"
                  className={`preset-btn ${activePreset === 'strict' ? 'active' : ''}`}
                  onClick={() => handleApplyPreset('strict')}
                >
                  Strict
                </button>
                <button
                  type="button"
                  className={`preset-btn ${activePreset === 'balanced' ? 'active' : ''}`}
                  onClick={() => handleApplyPreset('balanced')}
                >
                  Balanced
                </button>
                <button
                  type="button"
                  className={`preset-btn ${activePreset === 'lenient' ? 'active' : ''}`}
                  onClick={() => handleApplyPreset('lenient')}
                >
                  Lenient (Dev)
                </button>
              </div>

              <div className="io-group">
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="application/json,.json"
                  className="hidden-input"
                  onChange={handleImportJson}
                />
                <button type="button" className="action-btn compact" onClick={() => fileInputRef.current?.click()}>
                  Import JSON
                </button>
                <button type="button" className="action-btn compact" onClick={handleExportJson}>
                  Export JSON
                </button>
              </div>
            </div>

            {hasUnsavedChanges && (
              <div className="stage-banner">
                <span>Staged configuration changes pending. Apply to push to collector.</span>
                <div className="stage-actions">
                  <button type="button" className="action-btn compact" onClick={handleDiscardConfig}>
                    Discard
                  </button>
                  <button type="button" className="action-btn compact primary" onClick={handleApplyConfig}>
                    Apply Config
                  </button>
                </div>
              </div>
            )}

            {configNotice && (
              <div className={`config-notice ${configNotice.isError ? 'error' : ''}`}>
                {configNotice.text}
              </div>
            )}

            <div className="panel-grid">
              <section className="panel-card">
                <h2 className="graph-title">Thresholds & Debounce</h2>

                <div className="form-split">
                  <div className="form-group">
                    <label htmlFor="latency-warn">RTT Warn (ms)</label>
                    <input
                      id="latency-warn"
                      type="number"
                      min={10}
                      max={500}
                      className="form-input"
                      value={draftConfig.latencyWarnMs}
                      onChange={(e) => updateDraft('latencyWarnMs', Number(e.target.value) || 0)}
                    />
                  </div>
                  <div className="form-group">
                    <label htmlFor="latency-crit">RTT Critical (ms)</label>
                    <input
                      id="latency-crit"
                      type="number"
                      min={20}
                      max={1000}
                      className="form-input"
                      value={draftConfig.latencyCritMs}
                      onChange={(e) => updateDraft('latencyCritMs', Number(e.target.value) || 0)}
                    />
                  </div>
                </div>

                <div className="form-split">
                  <div className="form-group">
                    <label htmlFor="close-wait">CLOSE_WAIT Limit</label>
                    <input
                      id="close-wait"
                      type="number"
                      min={1}
                      max={100}
                      className="form-input"
                      value={draftConfig.closeWaitThreshold}
                      onChange={(e) => updateDraft('closeWaitThreshold', Number(e.target.value) || 1)}
                    />
                  </div>
                  <div className="form-group">
                    <label htmlFor="time-wait">TIME_WAIT Limit</label>
                    <input
                      id="time-wait"
                      type="number"
                      min={10}
                      max={1000}
                      className="form-input"
                      value={draftConfig.timeWaitThreshold}
                      onChange={(e) => updateDraft('timeWaitThreshold', Number(e.target.value) || 10)}
                    />
                  </div>
                </div>

                <div className="form-split">
                  <div className="form-group">
                    <label htmlFor="active-conn">Active Conn Limit</label>
                    <input
                      id="active-conn"
                      type="number"
                      min={50}
                      max={5000}
                      className="form-input"
                      value={draftConfig.activeConnThreshold}
                      onChange={(e) => updateDraft('activeConnThreshold', Number(e.target.value) || 50)}
                    />
                  </div>
                  <div className="form-group">
                    <label htmlFor="debounce-count">Consecutive Breaches</label>
                    <input
                      id="debounce-count"
                      type="number"
                      min={1}
                      max={10}
                      className="form-input"
                      value={draftConfig.debounceCount}
                      onChange={(e) => updateDraft('debounceCount', Math.max(1, Number(e.target.value) || 1))}
                    />
                  </div>
                </div>
              </section>

              <section className="panel-card">
                <h2 className="graph-title">Mitigation Guardrails</h2>

                <div className="form-row">
                  <div>
                    <div className="row-label">Autonomous Mitigation</div>
                    <div className="row-sub">Act on rogue PIDs when CLOSE_WAIT breaches</div>
                  </div>
                  <button
                    type="button"
                    className={`toggle-btn ${draftConfig.autoSigkill ? 'enabled' : ''}`}
                    onClick={() => updateDraft('autoSigkill', !draftConfig.autoSigkill)}
                  >
                    {draftConfig.autoSigkill ? 'ENABLED' : 'DISABLED'}
                  </button>
                </div>

                <div className="form-row">
                  <div>
                    <div className="row-label">Dry-Run / Audit-Only Mode</div>
                    <div className="row-sub">Log intended actions without sending signals</div>
                  </div>
                  <button
                    type="button"
                    className={`toggle-btn ${draftConfig.dryRunMode ? 'warn-enabled' : ''}`}
                    onClick={() => updateDraft('dryRunMode', !draftConfig.dryRunMode)}
                  >
                    {draftConfig.dryRunMode ? 'AUDIT ONLY' : 'ENFORCING'}
                  </button>
                </div>

                <div className="form-group">
                  <label htmlFor="signal-policy">Signal Escalation Policy</label>
                  <select
                    id="signal-policy"
                    className="form-input"
                    value={draftConfig.signalPolicy}
                    onChange={(e) => updateDraft('signalPolicy', e.target.value as SignalPolicy)}
                  >
                    <option value="SIGTERM_THEN_SIGKILL">Graceful (SIGTERM -&gt; Wait -&gt; SIGKILL)</option>
                    <option value="SIGKILL_IMMEDIATE">Immediate (SIGKILL)</option>
                  </select>
                </div>

                <div className="form-split">
                  <div className="form-group">
                    <label htmlFor="grace-sec">SIGTERM Grace (sec)</label>
                    <input
                      id="grace-sec"
                      type="number"
                      min={1}
                      max={120}
                      disabled={draftConfig.signalPolicy === 'SIGKILL_IMMEDIATE'}
                      className="form-input"
                      value={draftConfig.escalationGraceSec}
                      onChange={(e) => updateDraft('escalationGraceSec', Number(e.target.value) || 1)}
                    />
                  </div>
                  <div className="form-group">
                    <label htmlFor="cooldown-sec">Action Cooldown (sec)</label>
                    <input
                      id="cooldown-sec"
                      type="number"
                      min={0}
                      max={600}
                      className="form-input"
                      value={draftConfig.cooldownSec}
                      onChange={(e) => updateDraft('cooldownSec', Math.max(0, Number(e.target.value) || 0))}
                    />
                  </div>
                </div>

                <div className="form-group">
                  <label htmlFor="protected-procs">Protected Process Allowlist (comma-separated)</label>
                  <input
                    id="protected-procs"
                    type="text"
                    className="form-input"
                    value={draftConfig.protectedProcesses}
                    onChange={(e) => updateDraft('protectedProcesses', e.target.value)}
                    placeholder="systemd, sshd, postgres"
                  />
                </div>
              </section>

              <section className="panel-card">
                <h2 className="graph-title">Target Scope & Filtering</h2>

                <div className="form-split">
                  <div className="form-group">
                    <label htmlFor="socket-source">Socket Table Path</label>
                    <input
                      id="socket-source"
                      type="text"
                      className="form-input"
                      value={draftConfig.socketSource}
                      onChange={(e) => updateDraft('socketSource', e.target.value)}
                    />
                  </div>
                  <div className="form-group">
                    <label htmlFor="poll-interval">Poll Interval (ms)</label>
                    <input
                      id="poll-interval"
                      type="number"
                      min={500}
                      step={250}
                      className="form-input"
                      value={draftConfig.pollIntervalMs}
                      onChange={(e) => updateDraft('pollIntervalMs', Number(e.target.value) || 500)}
                    />
                  </div>
                </div>

                <div className="form-split">
                  <div className="form-group">
                    <label htmlFor="interface-scope">Network Interface</label>
                    <select
                      id="interface-scope"
                      className="form-input"
                      value={draftConfig.interfaceScope}
                      onChange={(e) => updateDraft('interfaceScope', e.target.value)}
                    >
                      <option value="all">all interfaces</option>
                      <option value="eth0">eth0</option>
                      <option value="ens33">ens33</option>
                      <option value="lo">lo (loopback)</option>
                    </select>
                  </div>
                  <div className="form-group">
                    <label htmlFor="port-mode">Port Filter Mode</label>
                    <select
                      id="port-mode"
                      className="form-input"
                      value={draftConfig.portFilterMode}
                      onChange={(e) => updateDraft('portFilterMode', e.target.value as PortFilterMode)}
                    >
                      <option value="ALL">Monitor All Ports</option>
                      <option value="INCLUDE">Include Only Listed</option>
                      <option value="EXCLUDE">Exclude Listed</option>
                    </select>
                  </div>
                </div>

                <div className="protocol-row">
                  <button
                    type="button"
                    className={`toggle-btn ${draftConfig.monitorIpv6 ? 'enabled' : ''}`}
                    onClick={() => updateDraft('monitorIpv6', !draftConfig.monitorIpv6)}
                  >
                    IPv6 (/proc/net/tcp6): {draftConfig.monitorIpv6 ? 'ON' : 'OFF'}
                  </button>
                  <button
                    type="button"
                    className={`toggle-btn ${draftConfig.monitorUdp ? 'enabled' : ''}`}
                    onClick={() => updateDraft('monitorUdp', !draftConfig.monitorUdp)}
                  >
                    UDP (/proc/net/udp): {draftConfig.monitorUdp ? 'ON' : 'OFF'}
                  </button>
                </div>

                <div className="form-group">
                  <label htmlFor="port-list">Target Ports (comma-separated)</label>
                  <input
                    id="port-list"
                    type="text"
                    disabled={draftConfig.portFilterMode === 'ALL'}
                    className="form-input"
                    value={draftConfig.portList}
                    onChange={(e) => updateDraft('portList', e.target.value)}
                    placeholder="80, 443, 5432, 8080"
                  />
                </div>

                <div className="form-group">
                  <label htmlFor="ip-ignore">IP / CIDR Ignore List</label>
                  <input
                    id="ip-ignore"
                    type="text"
                    className="form-input"
                    value={draftConfig.ipIgnoreList}
                    onChange={(e) => updateDraft('ipIgnoreList', e.target.value)}
                    placeholder="127.0.0.1/8, 10.0.0.1"
                  />
                </div>
              </section>

              <section className="panel-card">
                <div className="panel-header-row">
                  <h2 className="graph-title">Policy Manifest (JSON)</h2>
                  <span className={`sync-pill ${hasUnsavedChanges ? 'staged' : 'synced'}`}>
                    {hasUnsavedChanges ? 'STAGED DIFF' : 'SAVED'}
                  </span>
                </div>

                <pre className="json-preview">
                  {JSON.stringify(draftConfig, null, 2)}
                </pre>

                <div className="action-row">
                  <button
                    type="button"
                    className="action-btn"
                    disabled={!hasUnsavedChanges}
                    onClick={handleDiscardConfig}
                  >
                    Discard Draft
                  </button>
                  <button
                    type="button"
                    className="action-btn primary"
                    disabled={!hasUnsavedChanges}
                    onClick={handleApplyConfig}
                  >
                    Apply Config
                  </button>
                </div>
              </section>
            </div>
          </div>
        )}

        {activeTab === 'settings' && (
          <div className="panel-grid">
            <section className="panel-card">
              <h2 className="graph-title">Display & Chart Preferences</h2>

              <div className="form-row">
                <div>
                  <div className="row-label">Chart Gridlines</div>
                  <div className="row-sub">Show dashed grid behind latency trend</div>
                </div>
                <button
                  type="button"
                  className={`toggle-btn ${settings.showChartGrid ? 'enabled' : ''}`}
                  onClick={() => setSettings({ ...settings, showChartGrid: !settings.showChartGrid })}
                >
                  {settings.showChartGrid ? 'VISIBLE' : 'HIDDEN'}
                </button>
              </div>

              <div className="form-row">
                <div>
                  <div className="row-label">Line Curve Style</div>
                  <div className="row-sub">Smooth spline vs sharp linear segments</div>
                </div>
                <button
                  type="button"
                  className={`toggle-btn ${settings.smoothChartLine ? 'enabled' : ''}`}
                  onClick={() => setSettings({ ...settings, smoothChartLine: !settings.smoothChartLine })}
                >
                  {settings.smoothChartLine ? 'SMOOTH' : 'LINEAR'}
                </button>
              </div>

              <div className="form-row">
                <div>
                  <div className="row-label">24-Hour Timestamps</div>
                  <div className="row-sub">Use military time across charts and logs</div>
                </div>
                <button
                  type="button"
                  className={`toggle-btn ${settings.use24HourTime ? 'enabled' : ''}`}
                  onClick={() => setSettings({ ...settings, use24HourTime: !settings.use24HourTime })}
                >
                  {settings.use24HourTime ? '24H' : '12H'}
                </button>
              </div>

              <div className="form-group">
                <label htmlFor="log-filter">Minimum Log Severity</label>
                <select
                  id="log-filter"
                  className="form-input"
                  value={settings.logFilter}
                  onChange={(e) => setSettings({ ...settings, logFilter: e.target.value as LogFilter })}
                >
                  <option value="ALL">All Events (INFO, WARN, CRITICAL)</option>
                  <option value="WARN">Warnings & Critical Only</option>
                  <option value="CRITICAL">Critical Alerts Only</option>
                </select>
              </div>
            </section>

            <section className="panel-card">
              <h2 className="graph-title">Collector Connection & Buffer</h2>

              <div className="form-group">
                <label htmlFor="api-base-url">Telemetry API Base URL</label>
                <input
                  id="api-base-url"
                  type="url"
                  className="form-input"
                  value={settings.apiBaseUrl}
                  onChange={(e) => setSettings({ ...settings, apiBaseUrl: e.target.value })}
                  placeholder="http://localhost:8000/api"
                />
              </div>

              <div className="form-row">
                <div>
                  <div className="row-label">Live Telemetry Polling</div>
                  <div className="row-sub">Pause or resume requests to /telemetry</div>
                </div>
                <button
                  type="button"
                  className={`toggle-btn ${!settings.isPaused ? 'enabled' : ''}`}
                  onClick={() => setSettings({ ...settings, isPaused: !settings.isPaused })}
                >
                  {settings.isPaused ? 'PAUSED' : 'RUNNING'}
                </button>
              </div>

              <div className="form-group">
                <label htmlFor="max-history">Chart History Window (data points)</label>
                <input
                  id="max-history"
                  type="number"
                  min={5}
                  max={100}
                  className="form-input"
                  value={settings.maxHistoryPoints}
                  onChange={(e) => setSettings({ ...settings, maxHistoryPoints: Number(e.target.value) || 5 })}
                />
              </div>

              <div className="form-group">
                <label htmlFor="max-logs">Event Log Buffer Size</label>
                <input
                  id="max-logs"
                  type="number"
                  min={10}
                  max={500}
                  className="form-input"
                  value={settings.maxLogEntries}
                  onChange={(e) => setSettings({ ...settings, maxLogEntries: Number(e.target.value) || 10 })}
                />
              </div>

              <div className="action-row">
                <button type="button" className="action-btn" onClick={handleClearHistory}>
                  Clear Charts
                </button>
                <button type="button" className="action-btn" onClick={handleClearLogs}>
                  Clear Logs
                </button>
                <button type="button" className="action-btn danger" onClick={handleResetDefaults}>
                  Reset Defaults
                </button>
              </div>
            </section>
          </div>
        )}
      </div>
    </div>
  );
}