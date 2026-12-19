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
    listMembers: vi.fn(),
    createMember: vi.fn(),
    updateMember: vi.fn(),
  };
});

describe('Settings and Household inert-control fixes', () => {
  beforeEach(() => {
    api.checkHealth.mockReset();
    api.listGear.mockResolvedValue({ items: [], total: 0 });
    api.listMembers.mockReset();
    api.createMember.mockReset();
    api.updateMember.mockReset();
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

  it('Household Edit member control opens a real editor (not an inert no-op)', async () => {
    const user = userEvent.setup();
    api.listMembers.mockResolvedValue([
      { id: 'm1', name: 'Brandon', relationship: 'self', birth_date: null, is_active: true },
    ]);
    api.updateMember.mockResolvedValue({
      id: 'm1',
      name: 'Brandon',
      relationship: 'self',
      birth_date: null,
      is_active: true,
    });

    render(
      <MemoryRouter initialEntries={['/household']}>
        <App />
      </MemoryRouter>
    );

    expect(await screen.findByText('Brandon')).toBeInTheDocument();

    // No more misleading disabled "coming soon" affordance.
    expect(screen.queryByRole('button', { name: /edit.*coming soon/i })).not.toBeInTheDocument();

    const editButton = screen.getByRole('button', { name: /edit brandon/i });
    expect(editButton).toBeEnabled();
    await user.click(editButton);

    // Real editor opens with the member's current values.
    expect(await screen.findByRole('dialog', { name: /edit brandon/i })).toBeInTheDocument();
    expect(screen.getByLabelText(/^name/i)).toHaveValue('Brandon');
  });
});
