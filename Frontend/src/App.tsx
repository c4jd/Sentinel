import { useState, useEffect } from 'react';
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
  id: number;
  time: string;
  level: 'INFO' | 'WARN' | 'CRITICAL';
  message: string;
}

interface MetricCardProps {
  label: string;
  value: number | string;
  isWarning?: boolean;
  isCritical?: boolean;
}

function MetricCard({ label, value, isWarning, isCritical }: MetricCardProps) {
  let valueClass = "value";
  if (isCritical) valueClass += " critical";
  else if (isWarning) valueClass += " warning";

  return (
    <div className="card">
      <div className="label">{label}</div>
      <div className={valueClass}>{value}</div>
    </div>
  );
}

export default function App() {
  const [history, setHistory] = useState<TelemetryData[]>([]);
  

  const [logs, setLogs] = useState<LogEvent[]>([
    { id: Date.now(), time: new Date().toLocaleTimeString(), level: 'INFO', message: 'Sentinel Daemon initialized. Hooked into /proc/net/tcp.' }
  ]);

  useEffect(() => {
    const generateTelemetry = () => {
      const now = new Date();
      const timestamp = `${now.getHours()}:${now.getMinutes()}:${now.getSeconds()}`;
      
      const newLatency = Math.floor(Math.random() * 150) + 10;
      const newCloseWait = Math.floor(Math.random() * 20);
      
      const newPoint: TelemetryData = {
        time: timestamp,
        active_connections: Math.floor(Math.random() * 500) + 100,
        latency_ms: newLatency,
        close_wait_sockets: newCloseWait,
        time_wait_sockets: Math.floor(Math.random() * 100) + 20
      };


      setHistory(prevHistory => {
        const updatedHistory = [...prevHistory, newPoint];
        return updatedHistory.length > 20 ? updatedHistory.slice(1) : updatedHistory;
      });


      if (newLatency > 120) {
        setLogs(prev => [
          { id: Date.now(), time: timestamp, level: 'CRITICAL', message: `RTT Latency spike (${newLatency}ms). Dispatching alert.` },
          ...prev.slice(0, 49)
        ]);
      } else if (newCloseWait > 15) {
        setLogs(prev => [
          { id: Date.now() + 1, time: timestamp, level: 'WARN', message: `CLOSE_WAIT threshold breached (${newCloseWait}). Executing autonomous SIGKILL on rogue PID.` },
          ...prev.slice(0, 49)
        ]);
      }
    };

    generateTelemetry(); 
    const interval = setInterval(generateTelemetry, 2000); 
    
    return () => clearInterval(interval);
  }, []);

  const current = history[history.length - 1] || {
    active_connections: '--', latency_ms: '--', close_wait_sockets: '--', time_wait_sockets: '--'
  };

  const socketData = [
    { name: 'TIME_WAIT', value: Number(current.time_wait_sockets) || 0, color: '#d29922' },
    { name: 'CLOSE_WAIT', value: Number(current.close_wait_sockets) || 0, color: '#f85149' }
  ];

  return (
    <div className="dashboard-container">
      <header className="header">
        <h1>Sentinel</h1>
        <p>Live Node Diagnostics & Socket Inspection</p>
      </header>


      <main className="grid">
        <MetricCard label="Active Connections" value={current.active_connections} />
        <MetricCard 
          label="RTT Latency" 
          value={`${current.latency_ms}ms`}
          isWarning={Number(current.latency_ms) > 50}
          isCritical={Number(current.latency_ms) > 100}
        />
        <MetricCard 
          label="CLOSE_WAIT (Leak Risk)" 
          value={current.close_wait_sockets} 
          isCritical={Number(current.close_wait_sockets) > 10}
        />
        <MetricCard label="TIME_WAIT (Saturation)" value={current.time_wait_sockets} />
      </main>


      <div className="charts-grid">
        <div className="graph-container">
          <h2 className="graph-title">Network Latency Trend</h2>
          <div className="graph-wrapper">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={history} margin={{ top: 10, right: 30, left: 0, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#30363d" />
                <XAxis dataKey="time" stroke="#8b949e" fontSize={12} />
                <YAxis stroke="#8b949e" fontSize={12} />
                <RechartsTooltip contentStyle={{ backgroundColor: '#161b22', borderColor: '#30363d', color: '#c9d1d9' }} />
                <Line type="monotone" name="Latency (ms)" dataKey="latency_ms" stroke="#0b5705" strokeWidth={2} dot={false} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="graph-container">
          <h2 className="graph-title">Current Socket States</h2>
          <div className="graph-wrapper">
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
                <RechartsTooltip contentStyle={{ backgroundColor: '#161b22', borderColor: '#30363d', color: '#c9d1d9' }} itemStyle={{ color: '#c9d1d9' }}/>
                <Legend verticalAlign="bottom" height={36} iconType="circle" />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>


      <div className="log-container">
        <h2 className="graph-title">Dispatch & Sys Events</h2>
        <div className="log-window">
          {logs.map((log) => (
            <div key={log.id} className={`log-entry ${log.level.toLowerCase()}`}>
              <span className="log-time">[{log.time}]</span>
              <span className="log-level">[{log.level}]</span>
              <span className="log-message">{log.message}</span>
            </div>
          ))}
        </div>
      </div>
      
    </div>
  );
}