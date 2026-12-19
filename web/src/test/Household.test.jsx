import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import App from '../App';
import * as api from '../api/client';

vi.mock('../api/client', () => ({
  listMembers: vi.fn(),
  createMember: vi.fn(),
  updateMember: vi.fn(),
}));

function renderHousehold() {
  return render(
    <MemoryRouter initialEntries={['/household']}>
      <App />
    </MemoryRouter>
  );
}

const brandon = {
  id: 'm1',
  name: 'Brandon',
  relationship: 'self',
  birth_date: '1990-01-15',
  is_active: true,
};

describe('Household member management', () => {
  beforeEach(() => {
    api.listMembers.mockReset();
    api.createMember.mockReset();
    api.updateMember.mockReset();
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it('loads and displays members from the API', async () => {
    api.listMembers.mockResolvedValue([brandon]);

    renderHousehold();

    expect(await screen.findByText('Brandon')).toBeInTheDocument();
    expect(screen.getByText('self')).toBeInTheDocument();
    expect(screen.getByText('Born 1990-01-15')).toBeInTheDocument();
    expect(api.listMembers).toHaveBeenCalledTimes(1);
  });

  it('shows a load error when members cannot be fetched', async () => {
    api.listMembers.mockRejectedValue(new Error('Network down'));

    renderHousehold();

    expect(await screen.findByRole('status')).toHaveTextContent(/couldn't be loaded/i);
    expect(screen.getByRole('status')).toHaveTextContent(/network down/i);
  });

  it('adds a member via the API and shows it in the list', async () => {
    const user = userEvent.setup();
    api.listMembers.mockResolvedValue([]);
    api.createMember.mockResolvedValue({
      id: 'm2',
      name: 'Alex',
      relationship: 'spouse',
      birth_date: '1992-05-10',
      is_active: true,
    });

    renderHousehold();

    expect(await screen.findByText(/no household members yet/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /add member/i }));

    const dialog = await screen.findByRole('dialog', { name: /add household member/i });
    await user.type(within(dialog).getByLabelText(/^name/i), 'Alex');
    await user.selectOptions(within(dialog).getByLabelText(/relationship/i), 'spouse');
    await user.type(within(dialog).getByLabelText(/birth date/i), '1992-05-10');
    await user.click(within(dialog).getByRole('button', { name: /^add member$/i }));

    await waitFor(() => expect(api.createMember).toHaveBeenCalledWith({
      name: 'Alex',
      relationship: 'spouse',
      birth_date: '1992-05-10',
    }));

    expect(await screen.findByText('Alex')).toBeInTheDocument();
    expect(screen.getByText('spouse')).toBeInTheDocument();
    expect(screen.queryByRole('dialog', { name: /add household member/i })).not.toBeInTheDocument();
  });

  it('validates name is required when adding a member', async () => {
    const user = userEvent.setup();
    api.listMembers.mockResolvedValue([]);

    renderHousehold();
    await screen.findByText(/no household members yet/i);
    await user.click(screen.getByRole('button', { name: /add member/i }));

    const dialog = await screen.findByRole('dialog', { name: /add household member/i });
    // Bypass native required by submitting with spaces (trim -> empty).
    await user.type(within(dialog).getByLabelText(/^name/i), '   ');
    await user.click(within(dialog).getByRole('button', { name: /^add member$/i }));

    expect(await within(dialog).findByRole('alert')).toHaveTextContent(/name is required/i);
    expect(api.createMember).not.toHaveBeenCalled();
    expect(screen.getByRole('dialog', { name: /add household member/i })).toBeInTheDocument();
  });

  it('shows an API error when adding a member fails and keeps the form open', async () => {
    const user = userEvent.setup();
    api.listMembers.mockResolvedValue([]);
    api.createMember.mockRejectedValue({ response: { data: { detail: 'Name already exists' } } });

    renderHousehold();
    await screen.findByText(/no household members yet/i);
    await user.click(screen.getByRole('button', { name: /add member/i }));

    const dialog = await screen.findByRole('dialog', { name: /add household member/i });
    await user.type(within(dialog).getByLabelText(/^name/i), 'Alex');
    await user.click(within(dialog).getByRole('button', { name: /^add member$/i }));

    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Name already exists');
    expect(screen.getByRole('dialog', { name: /add household member/i })).toBeInTheDocument();
    // User's input is preserved so they can fix/retry.
    expect(within(dialog).getByLabelText(/^name/i)).toHaveValue('Alex');
  });

  it('edits a member via the API and updates the list', async () => {
    const user = userEvent.setup();
    api.listMembers.mockResolvedValue([brandon]);
    api.updateMember.mockResolvedValue({
      ...brandon,
      name: 'Brandon G',
      relationship: 'spouse',
      birth_date: '1991-02-20',
    });

    renderHousehold();
    expect(await screen.findByText('Brandon')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /edit brandon/i }));

    const dialog = await screen.findByRole('dialog', { name: /edit brandon/i });
    const nameInput = within(dialog).getByLabelText(/^name/i);
    expect(nameInput).toHaveValue('Brandon');
    expect(within(dialog).getByLabelText(/relationship/i)).toHaveValue('self');
    expect(within(dialog).getByLabelText(/birth date/i)).toHaveValue('1990-01-15');

    await user.clear(nameInput);
    await user.type(nameInput, 'Brandon G');
    await user.selectOptions(within(dialog).getByLabelText(/relationship/i), 'spouse');
    await user.clear(within(dialog).getByLabelText(/birth date/i));
    await user.type(within(dialog).getByLabelText(/birth date/i), '1991-02-20');
    await user.click(within(dialog).getByRole('button', { name: /save changes/i }));

    await waitFor(() => expect(api.updateMember).toHaveBeenCalledWith('m1', {
      name: 'Brandon G',
      relationship: 'spouse',
      birth_date: '1991-02-20',
    }));

    expect(await screen.findByText('Brandon G')).toBeInTheDocument();
    expect(screen.queryByText('Brandon')).not.toBeInTheDocument();
    expect(screen.queryByRole('dialog', { name: /edit/i })).not.toBeInTheDocument();
  });

  it('shows an API error when editing fails and keeps the dialog open', async () => {
    const user = userEvent.setup();
    api.listMembers.mockResolvedValue([brandon]);
    api.updateMember.mockRejectedValue(new Error('Server error'));

    renderHousehold();
    await screen.findByText('Brandon');
    await user.click(screen.getByRole('button', { name: /edit brandon/i }));

    const dialog = await screen.findByRole('dialog', { name: /edit brandon/i });
    const nameInput = within(dialog).getByLabelText(/^name/i);
    await user.clear(nameInput);
    await user.type(nameInput, 'Brandon Updated');
    await user.click(within(dialog).getByRole('button', { name: /save changes/i }));

    expect(await within(dialog).findByRole('alert')).toHaveTextContent(/server error/i);
    expect(screen.getByRole('dialog', { name: /edit brandon/i })).toBeInTheDocument();
    // Original list is unchanged.
    expect(screen.getByText('Brandon')).toBeInTheDocument();
  });
});
