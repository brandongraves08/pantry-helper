import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const STORAGE_KEY = 'pantry.apiBaseUrl';
const DEVICE_KEY = 'pantry.defaultDeviceId';

describe('api client runtime config', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.resetModules();
  });

  afterEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it('sanitizes a valid http(s) base URL and strips trailing slash', async () => {
    const mod = await import('../api/client');
    expect(mod.sanitizeApiBaseUrl('https://pantry.example.com/')).toBe('https://pantry.example.com');
    expect(mod.sanitizeApiBaseUrl('http://192.168.1.10:8000/api/')).toBe('http://192.168.1.10:8000/api');
  });

  it('treats blank values as "use default"', async () => {
    const mod = await import('../api/client');
    expect(mod.sanitizeApiBaseUrl('')).toBe('');
    expect(mod.sanitizeApiBaseUrl('   ')).toBe('');
    expect(mod.sanitizeApiBaseUrl(null)).toBe('');
  });

  it('rejects URLs with embedded credentials', async () => {
    const mod = await import('../api/client');
    expect(() => mod.sanitizeApiBaseUrl('https://user:secret@example.com')).toThrow(/credentials/i);
  });

  it('rejects non-http(s) URLs and malformed values', async () => {
    const mod = await import('../api/client');
    expect(() => mod.sanitizeApiBaseUrl('javascript:alert(1)')).toThrow(/http/i);
    expect(() => mod.sanitizeApiBaseUrl('not a url')).toThrow(/valid/i);
  });

  it('persists and reads the API base URL via localStorage', async () => {
    const mod = await import('../api/client');
    expect(mod.getStoredApiBaseUrl()).toBe('');
    mod.setStoredApiBaseUrl('https://pantry.example.com/');
    expect(localStorage.getItem(STORAGE_KEY)).toBe('https://pantry.example.com');
    expect(mod.getStoredApiBaseUrl()).toBe('https://pantry.example.com');
    expect(mod.getApiBaseUrl()).toBe('https://pantry.example.com');
  });

  it('clears stored API base URL when saving a blank value', async () => {
    localStorage.setItem(STORAGE_KEY, 'https://old.example.com');
    const mod = await import('../api/client');
    mod.setStoredApiBaseUrl('  ');
    expect(localStorage.getItem(STORAGE_KEY)).toBeNull();
  });

  it('falls back safely when stored API base URL is corrupt/unsafe', async () => {
    localStorage.setItem(STORAGE_KEY, 'https://user:secret@example.com');
    const mod = await import('../api/client');
    // Should not throw; should ignore the unsafe stored value.
    expect(mod.getStoredApiBaseUrl()).toBe('');
  });

  it('updates axios client baseURL when setting the API base URL', async () => {
    const mod = await import('../api/client');
    mod.setStoredApiBaseUrl('https://new-host.example.com');
    expect(mod.default.defaults.baseURL).toBe('https://new-host.example.com');
  });

  it('persists and reads the default device ID', async () => {
    const mod = await import('../api/client');
    expect(mod.getStoredDefaultDeviceId()).toBe('');
    expect(mod.setStoredDefaultDeviceId('  pantry-cam-001  ')).toBe('pantry-cam-001');
    expect(localStorage.getItem(DEVICE_KEY)).toBe('pantry-cam-001');
    expect(mod.getStoredDefaultDeviceId()).toBe('pantry-cam-001');
  });

  it('clears default device ID when blank', async () => {
    localStorage.setItem(DEVICE_KEY, 'pantry-cam-001');
    const mod = await import('../api/client');
    mod.setStoredDefaultDeviceId('');
    expect(localStorage.getItem(DEVICE_KEY)).toBeNull();
  });
});
