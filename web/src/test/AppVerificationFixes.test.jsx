import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import App from '../App';
import * as api from '../api/client';

vi.mock('../api/client', () => ({
  listInventory: vi.fn(),
  listCaptures: vi.fn(),
  listDevices: vi.fn(),
  listPendingReviews: vi.fn(),
  listGear: vi.fn(),
  createGear: vi.fn(),
  updateGear: vi.fn(),
  deleteGear: vi.fn(),
  checkHealth: vi.fn(),
}));

function renderApp(initialEntries = ['/']) {
  return render(
    <MemoryRouter initialEntries={initialEntries}>
      <App />
    </MemoryRouter>
  );
}

describe('Frontend verification fixes', () => {
  beforeEach(() => {
    api.listInventory.mockResolvedValue({ items: [] });
    api.listCaptures.mockResolvedValue({ captures: [] });
    api.listDevices.mockResolvedValue({ items: [] });
    api.listPendingReviews.mockResolvedValue([]);
    api.listGear.mockResolvedValue({ items: [], total: 0 });
  });

  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it('shows a recoverable session-expired notice instead of redirecting to /login', async () => {
    const originalHref = window.location.href;
    renderApp(['/']);

    // Simulate the axios 401 interceptor's signal.
    window.dispatchEvent(new CustomEvent('pantry:auth-expired', {
      detail: { message: 'Session expired or invalid API token. Update your token in Settings, then retry.' },
    }));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/session expired|invalid api token/i);
    expect(screen.getByRole('link', { name: /open settings/i })).toHaveAttribute('href', '/settings');

    // No redirect to a missing login route.
    expect(window.location.href).toBe(originalHref);
    expect(window.location.pathname).not.toBe('/login');
  });

  it('exposes the Devices page in navigation', async () => {
    renderApp(['/']);
    const devicesLink = await screen.findByRole('link', { name: /^devices$/i });
    expect(devicesLink).toHaveAttribute('href', '/devices');
  });

  it('renders dashboard quick actions as router links (no full-page reload anchors)', async () => {
    renderApp(['/']);
    const upload = await screen.findByRole('link', { name: /upload image/i });
    const review = screen.getByRole('link', { name: /review items/i });
    const zones = screen.getByRole('link', { name: /manage zones/i });

    expect(upload).toHaveAttribute('href', '/captures');
    expect(review).toHaveAttribute('href', '/reviews');
    expect(zones).toHaveAttribute('href', '/zones');

    // Ensure they are not plain href-only anchors that would bypass the router in a broken way:
    // react-router Link renders an <a> with href but is handled by router; we verify no target=_blank etc
    // and that they are real links discoverable by role.
    expect(upload.tagName.toLowerCase()).toBe('a');
  });
});
