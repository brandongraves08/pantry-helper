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

describe('Settings and Household inert-control fixes', () => {
  beforeEach(() => {
    api.checkHealth.mockReset();
    api.listGear.mockResolvedValue({ items: [], total: 0 });
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it('Settings Test Connection button runs a health check and shows result', async () => {
    const user = userEvent.setup();
    api.checkHealth.mockResolvedValue({ status: 'ok' });

    render(
      <MemoryRouter initialEntries={['/settings']}>
        <App />
      </MemoryRouter>
    );

    const btn = await screen.findByRole('button', { name: /test connection/i });
    expect(btn).toBeEnabled();
    await user.click(btn);

    await waitFor(() => expect(api.checkHealth).toHaveBeenCalledTimes(1));
    expect(await screen.findByRole('status')).toHaveTextContent(/connected/i);
  });

  it('Settings Test Connection shows an error when health check fails', async () => {
    const user = userEvent.setup();
    api.checkHealth.mockRejectedValue(new Error('Network down'));

    render(
      <MemoryRouter initialEntries={['/settings']}>
        <App />
      </MemoryRouter>
    );

    const btn = await screen.findByRole('button', { name: /test connection/i });
    await user.click(btn);

    expect(await screen.findByRole('status')).toHaveTextContent(/connection failed/i);
    expect(screen.getByRole('status')).toHaveTextContent(/network down/i);
  });

  it('Household Edit member control is explicitly not an inert no-op', async () => {
    // Render the Household page directly via App route
    // Household uses listMembers which falls back to a default member on error;
    // we don't mock it so the catch path renders the default Brandon member.
    render(
      <MemoryRouter initialEntries={['/household']}>
        <App />
      </MemoryRouter>
    );

    // Wait for the member to render (default fallback).
    expect(await screen.findByText('Brandon')).toBeInTheDocument();

    // The control should no longer be an active misleading "Edit" button.
    // It is either disabled/labeled as coming soon, or opens a real editor.
    const editButtons = screen.queryAllByRole('button', { name: /^edit$/i });
    // There should be no plain "Edit" button that looks actionable.
    expect(editButtons.length).toBe(0);

    // There should be an honest affordance.
    expect(screen.getByRole('button', { name: /edit.*coming soon/i })).toBeDisabled();
  });
});
