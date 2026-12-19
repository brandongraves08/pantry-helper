import { useState } from 'react';
import { Settings, Server, Database, Bell, Shield, Key } from 'lucide-react';
import {
  checkHealth,
  getApiBaseUrl,
  getStoredApiBaseUrl,
  getStoredDefaultDeviceId,
  sanitizeApiBaseUrl,
  setStoredApiBaseUrl,
  setStoredDefaultDeviceId,
} from '../api/client';

export default function SettingsPage() {
  const buildDefaultApiUrl = import.meta.env.VITE_API_URL || window.location.origin;
  const [apiUrl, setApiUrl] = useState(() => getStoredApiBaseUrl() || buildDefaultApiUrl);
  const [deviceId, setDeviceId] = useState(() => getStoredDefaultDeviceId());
  const [connectionStatus, setConnectionStatus] = useState({ state: 'idle', message: '' });
  const [saveStatus, setSaveStatus] = useState({ state: 'idle', message: '' });

  const handleSave = () => {
    try {
      const savedUrl = setStoredApiBaseUrl(apiUrl);
      const savedDeviceId = setStoredDefaultDeviceId(deviceId);
      setApiUrl(savedUrl || buildDefaultApiUrl);
      setDeviceId(savedDeviceId);
      setSaveStatus({
        state: 'success',
        message: `Saved. API requests now use ${getApiBaseUrl() || 'the same origin'}.`,
      });
    } catch (err) {
      setSaveStatus({
        state: 'error',
        message: err?.message || 'Could not save settings.',
      });
    }
  };

  const handleResetApiUrl = () => {
    setStoredApiBaseUrl('');
    setApiUrl(buildDefaultApiUrl);
    setSaveStatus({
      state: 'success',
      message: `Reset to build default (${buildDefaultApiUrl}).`,
    });
  };

  const handleTestConnection = async () => {
    setConnectionStatus({ state: 'testing', message: 'Testing connection…' });
    try {
      const data = await checkHealth();
      const statusLabel = data?.status || 'ok';
      setConnectionStatus({
        state: 'success',
        message: `Connected (${statusLabel}) via ${getApiBaseUrl() || 'same origin'}.`,
      });
    } catch (err) {
      const detail = err?.response?.data?.detail || err?.message || 'Unknown error';
      setConnectionStatus({
        state: 'error',
        message: `Connection failed: ${detail}`,
      });
    }
  };

  return (
    <div className="space-y-6">
      <h2 className="text-2xl font-bold text-gray-900">Settings</h2>

      {/* API Configuration */}
      <div className="bg-white rounded-xl border p-6">
        <div className="flex items-center gap-3 mb-4">
          <div className="p-2 bg-blue-50 rounded-lg text-blue-600">
            <Server size={20} />
          </div>
          <h3 className="text-lg font-semibold text-gray-900">API Configuration</h3>
        </div>

        <div className="space-y-4">
          <div>
            <label htmlFor="settings-api-url" className="block text-sm font-medium text-gray-700 mb-1">
              API Base URL
            </label>
            <input
              id="settings-api-url"
              type="text"
              value={apiUrl}
              onChange={(e) => setApiUrl(e.target.value)}
              placeholder={buildDefaultApiUrl}
              className="w-full px-4 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
            <p className="text-sm text-gray-500 mt-1">
              Backend server endpoint. Saved locally in this browser and used for API requests.
              Leave blank to use the build default (<code className="bg-gray-100 px-1 rounded">{buildDefaultApiUrl}</code>).
            </p>
          </div>

          <div>
            <label htmlFor="settings-device-id" className="block text-sm font-medium text-gray-700 mb-1">
              Default Device ID
            </label>
            <input
              id="settings-device-id"
              type="text"
              value={deviceId}
              onChange={(e) => setDeviceId(e.target.value)}
              placeholder="e.g. pantry-cam-001"
              className="w-full px-4 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
            <p className="text-sm text-gray-500 mt-1">
              Saved locally and preselected when uploading captures on this device.
            </p>
          </div>

          <div className="pt-4 border-t space-y-3">
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={handleSave}
                className="px-4 py-2 text-sm font-medium text-white bg-blue-600 rounded-lg hover:bg-blue-700"
              >
                Save settings
              </button>
              <button
                type="button"
                onClick={handleResetApiUrl}
                className="px-4 py-2 text-sm font-medium text-gray-700 bg-gray-100 rounded-lg hover:bg-gray-200"
              >
                Reset API URL to default
              </button>
              <button
                type="button"
                onClick={handleTestConnection}
                disabled={connectionStatus.state === 'testing'}
                className="px-4 py-2 text-sm font-medium text-blue-700 bg-blue-50 rounded-lg hover:bg-blue-100 disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {connectionStatus.state === 'testing' ? 'Testing…' : 'Test Connection'}
              </button>
            </div>
            <p className="text-xs text-gray-500">
              Test Connection uses the currently active API endpoint (the saved setting, or the build default).
              Saving a new URL re-points API requests immediately.
            </p>
            {saveStatus.message && (
              <p
                role="status"
                aria-label="Settings save status"
                className={`text-sm ${
                  saveStatus.state === 'success'
                    ? 'text-green-700'
                    : saveStatus.state === 'error'
                      ? 'text-red-700'
                      : 'text-gray-600'
                }`}
              >
                {saveStatus.message}
              </p>
            )}
            {connectionStatus.message && (
              <p
                role="status"
                aria-label="Connection test status"
                className={`text-sm ${
                  connectionStatus.state === 'success'
                    ? 'text-green-700'
                    : connectionStatus.state === 'error'
                      ? 'text-red-700'
                      : 'text-gray-600'
                }`}
              >
                {connectionStatus.message}
              </p>
            )}
          </div>
        </div>
      </div>

      {/* Vision Models */}
      <div className="bg-white rounded-xl border p-4 sm:p-6">
        <div className="flex items-center gap-3 mb-4">
          <div className="p-2 bg-purple-50 rounded-lg text-purple-600 shrink-0">
            <Database size={20} />
          </div>
          <h3 className="text-lg font-semibold text-gray-900">Vision Models</h3>
        </div>

        <div className="space-y-2">
          {[
            { name: 'meta/llama-3.2-11b-vision-instruct', status: 'active', cost: 'Free' },
            { name: 'meta/llama-3.2-90b-vision-instruct', status: 'available', cost: 'Free' },
            { name: 'microsoft/phi-3-vision-128k-instruct', status: 'available', cost: 'Free' },
          ].map((model) => (
            <div
              key={model.name}
              className={`flex items-center justify-between p-4 rounded-lg ${
                model.status === 'active' ? 'bg-blue-50 border border-blue-200' : 'bg-gray-50'
              }`}
            >
              <div>
                <p className="font-medium text-gray-900">{model.name}</p>
                <p className="text-sm text-gray-500">{model.cost}</p>
              </div>
              <span className={`px-3 py-1 text-xs font-medium rounded-full ${
                model.status === 'active'
                  ? 'bg-green-100 text-green-700'
                  : 'bg-gray-100 text-gray-600'
              }`}>
                {model.status}
              </span>
            </div>
          ))}
        </div>
      </div>

      {/* Notifications */}
      <div className="bg-white rounded-xl border p-4 sm:p-6">
        <div className="flex items-center gap-3 mb-4">
          <div className="p-2 bg-yellow-50 rounded-lg text-yellow-600 shrink-0">
            <Bell size={20} />
          </div>
          <h3 className="text-lg font-semibold text-gray-900">Notifications</h3>
        </div>

        <div className="space-y-3">
          <label className="flex items-center gap-3">
            <input type="checkbox" defaultChecked className="w-4 h-4 text-blue-600" />
            <span className="text-gray-700">Low stock alerts</span>
          </label>
          <label className="flex items-center gap-3">
            <input type="checkbox" defaultChecked className="w-4 h-4 text-blue-600" />
            <span className="text-gray-700">Expiry warnings</span>
          </label>
          <label className="flex items-center gap-3">
            <input type="checkbox" className="w-4 h-4 text-blue-600" />
            <span className="text-gray-700">Supply forecast alerts</span>
          </label>
          <label className="flex items-center gap-3">
            <input type="checkbox" className="w-4 h-4 text-blue-600" />
            <span className="text-gray-700">Review queue notifications</span>
          </label>
        </div>
      </div>

      {/* Security */}
      <div className="bg-white rounded-xl border p-4 sm:p-6">
        <div className="flex items-center gap-3 mb-4">
          <div className="p-2 bg-green-50 rounded-lg text-green-600 shrink-0">
            <Shield size={20} />
          </div>
          <h3 className="text-lg font-semibold text-gray-900">Security</h3>
        </div>

        <div className="flex items-center justify-between p-4 bg-gray-50 rounded-lg">
          <div className="flex items-center gap-3">
            <Key size={20} className="text-gray-500" />
            <div>
              <p className="font-medium text-gray-900">Device Token</p>
              <p className="text-sm text-gray-500">••••••••••••••••</p>
            </div>
          </div>
          <button
            type="button"
            disabled
            title="Token regeneration coming soon"
            className="text-sm font-medium text-gray-400 cursor-not-allowed"
          >
            Regenerate (coming soon)
          </button>
        </div>
      </div>

      {/* System Info */}
      <div className="bg-gray-50 rounded-xl border p-6">
        <h3 className="text-sm font-semibold text-gray-700 mb-4">System Information</h3>
        <div className="grid grid-cols-2 gap-4 text-sm">
          <div>
            <p className="text-gray-500">Web UI Version</p>
            <p className="font-medium text-gray-900">0.1.0</p>
          </div>
          <div>
            <p className="text-gray-500">API Version</p>
            <p className="font-medium text-gray-900">1.0.0</p>
          </div>
          <div>
            <p className="text-gray-500">Database</p>
            <p className="font-medium text-gray-900">SQLite</p>
          </div>
          <div>
            <p className="text-gray-500">Last Build</p>
            <p className="font-medium text-gray-900">{new Date().toLocaleString()}</p>
          </div>
        </div>
      </div>
    </div>
  );
}
