import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import Dashboard from '../pages/Dashboard';
import * as api from '../api/client';

vi.mock('../api/client', () => ({
  listInventory: vi.fn(),
  listCaptures: vi.fn(),
  listDevices: vi.fn(),
  listPendingReviews: vi.fn(),
  getZonesByDevice: vi.fn(),
}));

function renderDashboard() {
  return render(
    <MemoryRouter>
      <Dashboard />
    </MemoryRouter>
  );
}

describe('Dashboard stat cards', () => {
  beforeEach(() => {
    // Use real timers but pin "now" so isToday() is deterministic.
    const fixedNow = new Date(2026, 11, 19, 12, 0, 0); // local time
    vi.spyOn(Date, 'now').mockReturnValue(fixedNow.getTime());
    // Make `new Date()` with no args return fixedNow; preserve other Date behavior.
    const RealDate = Date;
    const MockDate = class extends RealDate {
      constructor(...args) {
        if (args.length === 0) {
          super(fixedNow.getTime());
        } else {
          super(...args);
        }
      }
      static now() {
        return fixedNow.getTime();
      }
    };
    MockDate.parse = RealDate.parse;
    MockDate.UTC = RealDate.UTC;
    vi.stubGlobal('Date', MockDate);

    api.listInventory.mockResolvedValue({ items: [{ id: 'i1' }, { id: 'i2' }, { id: 'i3' }] });
    api.listCaptures.mockResolvedValue({
      captures: [
        // Today (should count for Today's Captures)
        { id: 'c1', status: 'complete', captured_at: '2026-12-19T09:00:00', trigger_type: 'manual' },
        // Today but not complete (still captured today)
        { id: 'c2', status: 'analyzing', captured_at: '2026-12-19T10:00:00', trigger_type: 'manual' },
        // Yesterday (must NOT count as today)
        { id: 'c3', status: 'complete', captured_at: '2026-12-18T23:59:00', trigger_type: 'manual' },
        // Older complete (must NOT count as today)
        { id: 'c4', status: 'complete', captured_at: '2026-12-10T08:00:00', trigger_type: 'manual' },
      ],
    });
    api.listDevices.mockResolvedValue({ items: [{ id: 'd1' }, { id: 'd2' }] });
    // Real pending review queue (2 items) — different from "analyzing captures" (1 item).
    api.listPendingReviews.mockResolvedValue([
      { id: 'r1', capture_id: 'c9', status: 'pending' },
      { id: 'r2', capture_id: 'c8', status: 'pending' },
    ]);
    // Two devices but only 1 active zone total; must NOT fall back to device count (2).
    api.getZonesByDevice.mockImplementation(async (deviceId) => {
      if (deviceId === 'd1') return [{ id: 'z1', is_active: true }, { id: 'z2', is_active: false }];
      return [];
    });
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('shows real stats (no fabricated trend) and labels match values', async () => {
    const { container } = renderDashboard();

    // Values settle after async load.
    await waitFor(() => {
      expect(screen.getByText('3')).toBeInTheDocument(); // total items
    });

    // Total Items = inventory items count.
    expect(screen.getByText('Total Items')).toBeInTheDocument();
    expect(screen.getByText('3')).toBeInTheDocument();

    // Today's Captures = captures taken today (2), NOT "complete among last 5" (which would be 3).
    const todayCard = screen.getByText("Today's Captures").closest('div');
    expect(todayCard).toHaveTextContent('2');
    expect(todayCard).not.toHaveTextContent('3');

    // Pending Reviews = actual review queue length (2), NOT analyzing captures (1).
    const reviewsCard = screen.getByText('Pending Reviews').closest('div');
    expect(reviewsCard).toHaveTextContent('2');
    expect(reviewsCard).not.toHaveTextContent('1');

    // Active Zones = active zones count (1), NOT device count fallback (2).
    const zonesCard = screen.getByText('Active Zones').closest('div');
    expect(zonesCard).toHaveTextContent('1');
    expect(zonesCard).not.toHaveTextContent('2');

    // No hardcoded/fabricated trend when there is no trend data.
    expect(container).not.toHaveTextContent('+12%');
    expect(container).not.toHaveTextContent('12%');

    // Confirm we used the real review queue source.
    expect(api.listPendingReviews).toHaveBeenCalled();
  });

  it('shows zero (not device count) when there are no active zones', async () => {
    api.getZonesByDevice.mockResolvedValue([]);
    api.listDevices.mockResolvedValue({ items: [{ id: 'd1' }, { id: 'd2' }, { id: 'd3' }] });

    renderDashboard();

    await waitFor(() => {
      expect(screen.getByText('Active Zones')).toBeInTheDocument();
    });

    const zonesCard = screen.getByText('Active Zones').closest('div');
    expect(zonesCard).toHaveTextContent('0');
  });
});
