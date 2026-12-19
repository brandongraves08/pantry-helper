import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import App from '../App';
import * as api from '../api/client';

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    checkHealth: vi.fn(),
    listGear: vi.fn(),
  };
});

describe('Settings API config (issue #13)', () => {
  beforeEach(() => {
    localStorage.clear();
    api.checkHealth.mockReset();
    api.listGear.mockResolvedValue({ items: [], total: 0 });
  });

  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
    localStorage.clear();
  });

  it('shows the effective default API URL and a save control', async () => {
    render(
      <MemoryRouter initialEntries={['/settings']}>
        <App />
      </MemoryRouter>
    );

    const apiInput = await screen.findByLabelText(/api base url/i);
    expect(apiInput).toHaveValue(window.location.origin);
    expect(screen.getByRole('button', { name: /save settings/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /reset api url to default/i })).toBeInTheDocument();
  });

  it('saves a custom API base URL and uses it for subsequent API requests', async () => {
    const user = userEvent.setup();
    api.checkHealth.mockResolvedValue({ status: 'ok' });

    render(
      <MemoryRouter initialEntries={['/settings']}>
        <App />
      </MemoryRouter>
    );

    const apiInput = await screen.findByLabelText(/api base url/i);
    await user.clear(apiInput);
    await user.type(apiInput, 'https://pantry.example.com/');
    await user.click(screen.getByRole('button', { name: /save settings/i }));

    expect(await screen.findByText(/Saved\. API requests now use/i)).toBeInTheDocument();
    expect(localStorage.getItem('pantry.apiBaseUrl')).toBe('https://pantry.example.com');
    expect(api.default.defaults.baseURL).toBe('https://pantry.example.com');

    await user.click(screen.getByRole('button', { name: /test connection/i }));
    await waitFor(() => expect(api.checkHealth).toHaveBeenCalled());
    expect(await screen.findByText(/connected .*pantry\.example\.com/i)).toBeInTheDocument();
  });

  it('rejects unsafe URLs with embedded credentials and does not persist them', async () => {
    const user = userEvent.setup();

    render(
      <MemoryRouter initialEntries={['/settings']}>
        <App />
      </MemoryRouter>
    );

    const apiInput = await screen.findByLabelText(/api base url/i);
    await user.clear(apiInput);
    await user.type(apiInput, 'https://user:secret@example.com');
    await user.click(screen.getByRole('button', { name: /save settings/i }));

    expect(await screen.findByText(/must not include credentials/i)).toBeInTheDocument();
    expect(localStorage.getItem('pantry.apiBaseUrl')).toBeNull();
  });

  it('resets API URL to the build default', async () => {
    const user = userEvent.setup();
    localStorage.setItem('pantry.apiBaseUrl', 'https://old.example.com');

    render(
      <MemoryRouter initialEntries={['/settings']}>
        <App />
      </MemoryRouter>
    );

    const apiInput = await screen.findByLabelText(/api base url/i);
    expect(apiInput).toHaveValue('https://old.example.com');

    await user.click(screen.getByRole('button', { name: /reset api url to default/i }));

    expect(localStorage.getItem('pantry.apiBaseUrl')).toBeNull();
    expect(apiInput).toHaveValue(window.location.origin);
    expect(await screen.findByText(/reset to build default/i)).toBeInTheDocument();
  });

  it('persists the default device ID for captures', async () => {
    const user = userEvent.setup();

    render(
      <MemoryRouter initialEntries={['/settings']}>
        <App />
      </MemoryRouter>
    );

    const deviceInput = await screen.findByLabelText(/default device id/i);
    await user.clear(deviceInput);
    await user.type(deviceInput, 'pantry-cam-002');
    await user.click(screen.getByRole('button', { name: /save settings/i }));

    expect(localStorage.getItem('pantry.defaultDeviceId')).toBe('pantry-cam-002');
  });
});
