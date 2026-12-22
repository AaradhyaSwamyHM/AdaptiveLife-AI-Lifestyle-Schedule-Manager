import { beforeAll, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import '@testing-library/jest-dom/vitest';
import { AuthScreen } from './features/auth/AuthScreen';
import { AuthProvider } from './app/AuthContext';
import { ProposalBanner } from './components/ProposalBanner';
import { HomeSchedulePage } from './features/timetable/HomeSchedulePage';
import { ProfilePage } from './features/profile/ProfilePage';
import { ChatbotPage } from './features/chatbot/ChatbotPage';
import { api } from './services/api';

beforeAll(() => {
  if (typeof globalThis.ResizeObserver === 'undefined') {
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    } as unknown as typeof ResizeObserver;
  }
  if (!globalThis.localStorage) {
    const store = new Map<string, string>();
    Object.defineProperty(globalThis, 'localStorage', {
      configurable: true,
      value: {
        getItem: (k: string) => store.get(k) ?? null,
        setItem: (k: string, v: string) => store.set(k, String(v)),
        removeItem: (k: string) => store.delete(k),
        clear: () => store.clear(),
        key: (i: number) => Array.from(store.keys())[i] ?? null,
        get length() {
          return store.size;
        },
      },
    });
  }
});

describe('AdaptiveLife Frontend Components', () => {
  it('removes Recover tab and shows Forgot password OTP flow with 2-minute resend timer', async () => {
    vi.spyOn(api, 'requestOtp').mockResolvedValue({
      sent: true,
      email_configured: true,
      resend_after_seconds: 120,
      expires_in_seconds: 600,
      message: 'A 6-digit OTP has been sent to user@gmail.com.',
    });
    render(
      <AuthProvider>
        <AuthScreen />
      </AuthProvider>
    );
    expect(screen.getAllByRole('button', { name: /Sign In/i })).toHaveLength(2);
    expect(screen.getByRole('button', { name: /Register/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Recover$/i })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Forgot password\?/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Forgot password\?/i }));
    fireEvent.change(screen.getByLabelText(/Gmail \/ Email Address/i), { target: { value: 'user@gmail.com' } });
    fireEvent.click(screen.getByRole('button', { name: /Send OTP/i }));

    expect(await screen.findByText(/Verify OTP/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Resend in 0[12]:/i })).toBeDisabled();
  });

  it('renders schedule proposal with explicit Approve and Reject actions', () => {
    const onApprove = vi.fn();
    const onReject = vi.fn();
    render(
      <ProposalBanner
        isOnline={true}
        onApprove={onApprove}
        onReject={onReject}
        proposal={{
          proposal_id: 'prop-1',
          status: 'pending',
          based_on_version: 2,
          reason_summary: 'Task delayed',
          trigger_reason: 'Delayed DSA assignment by 30 min',
          changes: [
            {
              task_id: 't1',
              task_name: 'DSA Assignment',
              old_start: '2026-12-16T10:00:00Z',
              old_end: '2026-12-16T11:00:00Z',
              new_start: '2026-12-16T11:30:00Z',
              new_end: '2026-12-16T12:30:00Z',
              reason: 'Deadline urgency',
            },
          ],
          proposed_sessions: [],
          unchanged_count: 1,
          reason_codes: ['Deadline urgency'],
          unallocated_work: [],
          unallocated_minutes: 0,
          requires_approval: true,
        }}
      />
    );
    expect(screen.getByText(/Proposed Adaptive Schedule Update/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Approve/i })).toBeEnabled();
    expect(screen.getByRole('button', { name: /Reject/i })).toBeEnabled();
  });

  it('renders HomeSchedulePage with ongoing, upcoming, previous task details and generated timetable', async () => {
    const now = new Date();
    const yyyy = now.getFullYear();
    const mm = String(now.getMonth() + 1).padStart(2, '0');
    const dd = String(now.getDate()).padStart(2, '0');
    const todayStr = `${yyyy}-${mm}-${dd}`;
    const tomorrow = new Date(now.getTime() + 86400000);
    const tomorrowStr = `${tomorrow.getFullYear()}-${String(tomorrow.getMonth() + 1).padStart(2, '0')}-${String(tomorrow.getDate()).padStart(2, '0')}`;

    vi.spyOn(api, 'getDailySchedule').mockResolvedValue({
      date: todayStr,
      timezone: 'Asia/Kolkata',
      schedule_version: 2,
      sessions: [
        {
          id: 's1',
          task_id: 't1',
          task_name: 'DSA Graph Practice',
          category: 'Academics',
          priority: 5,
          start_at: `${todayStr}T09:00:00`,
          end_at: `${todayStr}T10:30:00`,
          local_start: `${todayStr}T09:00:00`,
          local_end: `${todayStr}T10:30:00`,
          planned_minutes: 90,
          status: 'planned',
          source: 'scheduler',
        },
      ],
      fixed_commitments: [],
      overdue_tasks: [],
      pending_proposal: {
        proposal_id: 'prop-2',
        status: 'pending',
        based_on_version: 2,
        reason_summary: 'Added task',
        trigger_reason: 'Added OS Notes',
        changes: [],
        proposed_sessions: [
          {
            id: 'ps1',
            task_id: 't2',
            task_name: 'OS Notes Prep',
            start_at: `${todayStr}T14:00:00`,
            end_at: `${todayStr}T15:00:00`,
            planned_minutes: 60,
            reasons: ['Deadline urgency'],
          },
        ],
        unchanged_count: 1,
        reason_codes: ['Added task'],
        unallocated_work: [],
        unallocated_minutes: 0,
        requires_approval: true,
      },
    });

    vi.spyOn(api, 'listTasks').mockResolvedValue({
      count: 3,
      items: [
        {
          id: 't1',
          user_id: 'u1',
          name: 'DSA Graph Practice',
          description: 'Trees and shortest paths',
          category: 'Academics',
          daily_hours: 1.5,
          estimated_minutes: 180,
          remaining_minutes: 90,
          start_date: todayStr,
          deadline: tomorrowStr,
          priority: 5,
          status: 'in_progress',
          progress_percent: 50,
          created_at: `${todayStr}T06:00:00Z`,
          updated_at: `${todayStr}T06:00:00Z`,
        },
        {
          id: 't2',
          user_id: 'u1',
          name: 'OS Notes Prep',
          description: 'Paging and deadlock summary',
          category: 'Academics',
          daily_hours: 1,
          estimated_minutes: 60,
          remaining_minutes: 60,
          start_date: tomorrowStr,
          deadline: tomorrowStr,
          priority: 3,
          status: 'pending',
          progress_percent: 0,
          created_at: `${todayStr}T06:00:00Z`,
          updated_at: `${todayStr}T06:00:00Z`,
        },
        {
          id: 't3',
          user_id: 'u1',
          name: 'Morning Run',
          description: '3km cardio',
          category: 'Health & Fitness',
          daily_hours: 0.5,
          estimated_minutes: 30,
          remaining_minutes: 0,
          start_date: todayStr,
          deadline: todayStr,
          priority: 2,
          status: 'completed',
          progress_percent: 100,
          created_at: `${todayStr}T05:00:00Z`,
          updated_at: `${todayStr}T06:00:00Z`,
        },
      ],
    });

    render(
      <AuthProvider>
        <HomeSchedulePage onNavigate={vi.fn()} onInspectTask={vi.fn()} onEditTask={vi.fn()} />
      </AuthProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/My Tasks Overview/i)).toBeInTheDocument();
    });
    expect(screen.queryByRole('button', { name: /Add New Task/i })).not.toBeInTheDocument();
    const overviewEl = screen.getByText(/My Tasks Overview/i);
    const timetableEl = screen.getByRole('button', { name: /Daily Timetable/i });
    expect(
      overviewEl.compareDocumentPosition(timetableEl) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
    expect(screen.getByText(/Ongoing Tasks \(1\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Upcoming Tasks \(1\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Previous Tasks \(1\)/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Trees and shortest paths/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/Generated Daily Timetable Preview/i)).toBeInTheDocument();
    expect(screen.getAllByText('OS Notes Prep').length).toBeGreaterThanOrEqual(1);
  });

  it('renders ProfilePage with separate Profile, Routine, Settings, Notifications, and Account tabs', async () => {
    const availSpy = vi.spyOn(api, 'getAvailability').mockResolvedValue({ windows: [], fixed_commitments: [] });

    render(
      <AuthProvider>
        <ProfilePage onNotificationsChanged={vi.fn()} />
      </AuthProvider>
    );

    await waitFor(() => expect(availSpy).toHaveBeenCalled());

    expect(screen.getByRole('tab', { name: /Profile/i })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /Routine & Schedule/i })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /App Settings/i })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /Notifications/i })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /Account & Privacy/i })).toBeInTheDocument();

    expect(screen.getByText(/Personal Details/i)).toBeInTheDocument();
    expect(screen.queryByText(/Profile Summary/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/^Time Zone$/i)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Auto-Detect Region/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('tab', { name: /App Settings/i }));
    expect(screen.getByText(/Language, Voice & Appearance/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('tab', { name: /Notifications/i }));
    expect(screen.getByText(/Smart Reminders & Quiet Hours/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('tab', { name: /Account & Privacy/i }));
    expect(screen.getByText(/Session & Account Controls/i)).toBeInTheDocument();
  });

  it('renders TARS with settings drawer (avatars, themes, chat colors, voice accents) and hides intent labels', async () => {
    vi.spyOn(api, 'getChatHistory').mockResolvedValue({
      session_id: 's1',
      assistant_name: 'TARS',
      ollama_available: true,
      ollama_model: 'phi4-mini:latest',
      whisper_available: true,
      whisper_model: 'small.en',
      tts_available: true,
      messages: [
        {
          id: 'm1',
          role: 'user',
          content: 'tell my sleep timings',
          detected_language: 'en',
          intent: 'SHOW_DAILY_ROUTINE',
          created_at: new Date().toISOString(),
        },
        {
          id: 'm2',
          role: 'assistant',
          content: 'Your bedtime is set to 11:00 PM.',
          detected_language: 'en',
          intent: 'SHOW_DAILY_ROUTINE',
          created_at: new Date().toISOString(),
        },
      ],
    });

    render(
      <AuthProvider>
        <ChatbotPage />
      </AuthProvider>
    );

    expect(screen.getByText(/I'm TARS/i)).toBeInTheDocument();
    // Technical status bar clutter MUST NOT be displayed
    expect(screen.queryByText(/phi4-mini/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Neural TTS/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/small\.en/i)).not.toBeInTheDocument();
    // Intent debug labels MUST NOT be shown after messages!
    expect(screen.queryByText(/SHOW_DAILY_ROUTINE/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/HELP_FALLBACK/i)).not.toBeInTheDocument();

    // Open nested Settings menu -> only categories shown first!
    fireEvent.click(screen.getByLabelText(/TARS settings/i));
    expect(screen.getByRole('button', { name: /^Avatar/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Theme/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Chat Colors/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Voice & Accent/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Personality & Style/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Chat Preferences/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Custom Instructions/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^Data & Storage/i })).toBeInTheDocument();
    // Sub-options hidden until clicking their category!
    expect(screen.queryByRole('button', { name: /Dragon/i })).not.toBeInTheDocument();

    // Drill into Avatar -> expanded animals, classic & people avatars appear
    fireEvent.click(screen.getByRole('button', { name: /^Avatar/i }));
    expect(screen.getByRole('button', { name: /Fox/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Dragon/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Penguin/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Astronaut/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^[^\w]*Man$/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^[^\w]*Woman$/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Developer/i })).toBeInTheDocument();

    // Back -> drill into Voice & Accent
    fireEvent.click(screen.getByLabelText(/Back to settings/i));
    fireEvent.click(screen.getByRole('button', { name: /^Voice & Accent/i }));
    expect(screen.getByLabelText(/TARS English voice accent/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Speech speed/i)).toBeInTheDocument();
    expect(screen.getByText(/Speak replies when I use voice/i)).toBeInTheDocument();

    // Back -> drill into Personality & Style
    fireEvent.click(screen.getByLabelText(/Back to settings/i));
    fireEvent.click(screen.getByRole('button', { name: /^Personality & Style/i }));
    expect(screen.getByRole('button', { name: /Coach/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /75%/i })).toBeInTheDocument();

    expect(screen.getByText(/Show my weekly progress/i)).toBeInTheDocument();
    expect(screen.getByText(/Update my study schedule/i)).toBeInTheDocument();
    expect(screen.getByText(/Reschedule a task/i)).toBeInTheDocument();
    expect(screen.getByText(/Give me a productivity summary/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Voice input/i)).toBeInTheDocument();
  });

  it('does not auto-speak replies to typed messages', async () => {
    const ttsSpy = vi.spyOn(api, 'synthesizeSpeech').mockResolvedValue(new Blob(['mp3'], { type: 'audio/mpeg' }));
    vi.spyOn(api, 'getChatHistory').mockResolvedValue({
      session_id: 's1',
      assistant_name: 'TARS',
      ollama_available: true,
      ollama_model: 'phi4-mini:latest',
      whisper_available: true,
      whisper_model: 'base.en',
      tts_available: true,
      messages: [],
    });
    vi.spyOn(api, 'sendChatMessage').mockResolvedValue({
      session_id: 's1',
      message: {
        id: 'r1',
        role: 'assistant',
        content: 'Hello there!',
        detected_language: 'en',
        created_at: new Date().toISOString(),
      },
      intent: 'GREETING',
      detected_language: 'en',
      ollama_available: true,
      pending_confirmation: null,
      proposal: null,
      sources: [],
    });

    render(
      <AuthProvider>
        <ChatbotPage />
      </AuthProvider>
    );

    const input = screen.getByPlaceholderText(/Talk or type to TARS/i);
    fireEvent.change(input, { target: { value: 'hello' } });
    fireEvent.submit(input.closest('form')!);

    expect(await screen.findByText('Hello there!')).toBeInTheDocument();
    expect(ttsSpy).not.toHaveBeenCalled();
  });

  it('shows 8 app themes in Profile App Settings and Device Screen-Lock Security in Account & Privacy', async () => {
    const { ProfilePage } = await import('./features/profile/ProfilePage');
    vi.spyOn(api, 'getAvailability').mockResolvedValue({ windows: [], fixed_commitments: [] });

    render(
      <AuthProvider>
        <ProfilePage onNotificationsChanged={() => {}} />
      </AuthProvider>
    );

    fireEvent.click(screen.getByRole('tab', { name: /App Settings/i }));
    for (const label of ['Lavender', 'Ocean Breeze', 'Sage Garden', 'Warm Rose', 'Midnight Navy', 'Forest Night', 'Twilight Plum', 'True AMOLED']) {
      expect(screen.getByRole('button', { name: new RegExp(label, 'i') })).toBeInTheDocument();
    }
    fireEvent.click(screen.getByRole('button', { name: /Forest Night/i }));
    expect(document.documentElement.getAttribute('data-theme')).toBe('forest-dark');

    fireEvent.click(screen.getByRole('tab', { name: /Account & Privacy/i }));
    expect(screen.getByText(/Device Screen-Lock Security/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Delete Account/i }));
    expect(screen.getByLabelText(/Account Password/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Delete Permanently/i })).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Type DELETE to confirm/i), { target: { value: 'DELETE' } });
    // Still disabled until password is entered!
    expect(screen.getByRole('button', { name: /Delete Permanently/i })).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Account Password/i), { target: { value: 'Password123!' } });
    expect(screen.getByRole('button', { name: /Delete Permanently/i })).toBeEnabled();
  });

  it('orders ProgressPage tabs as Live Task, Daily Summary, Category, Weekly Report and defaults to Live Task', async () => {
    const { ProgressPage } = await import('./features/progress/ProgressPage');
    vi.spyOn(api, 'getWeeklyReport').mockResolvedValue({
      week_start: '2026-12-20',
      week_end: '2026-12-26',
      date_range_label: 'Dec 20–26',
      kpis: {
        tasks_completed: { count: 0, percent: 0 },
        tasks_pending: { count: 1, percent: 100 },
        tasks_delayed: { count: 0, percent: 0 },
        goal_progress: { percent: 0, delta_percent: 0 },
      },
      daily_completion: [],
      task_distribution: { total: 1, completed: 0, pending: 1, delayed: 0 },
      weekly_productivity_trend: [],
      key_insights: [],
      top_productive_time_slots: [],
      learning_evidence: { enabled: true, evidence_count: 0, evidence_window_start: null },
      evaluation_metrics: {
        schedule_adherence: 0,
        task_overrun_rate: 0,
        task_completion_rate: 0,
        session_sample_count: 0,
      },
    });
    vi.spyOn(api, 'getDailyReport').mockResolvedValue({
      date: '2026-12-22',
      tasks_total: 1,
      tasks_completed: 0,
      tasks_pending: 1,
      tasks_delayed: 0,
      sessions_planned: 0,
      sessions_completed: 0,
      sessions_skipped: 0,
      planned_minutes: 0,
      completed_minutes: 0,
      schedule_adherence: 0,
      task_overrun_rate: 0,
    });
    vi.spyOn(api, 'getCategoryReport').mockResolvedValue({
      from_date: '2026-12-20',
      to_date: '2026-12-26',
      total_tasks: 1,
      categories: [],
    });
    vi.spyOn(api, 'listTasks').mockResolvedValue({ count: 0, items: [] });

    render(<ProgressPage onInspectTask={() => {}} />);
    expect(await screen.findByText(/Live Task Statuses/i)).toBeInTheDocument();
    const labels = screen
      .getAllByRole('button')
      .map((b) => b.textContent?.trim() || '')
      .filter((t) => /Live Task|Daily Summary|Category|Weekly Report/.test(t));
    expect(labels).toEqual(['Live Task (0)', 'Daily Summary', 'Category', 'Weekly Report']);
  });

  it('uses HH:MM daily time input in TasksPage and shows automatic timer in TaskDetailModal', async () => {
    const { TasksPage } = await import('./features/tasks/TasksPage');
    const { TaskDetailModal } = await import('./components/TaskDetailModal');

    vi.spyOn(api, 'listTasks').mockResolvedValue({ count: 0, items: [] });
    render(
      <AuthProvider>
        <TasksPage editingTask={null} onClearEdit={() => {}} onInspectTask={() => {}} />
      </AuthProvider>
    );

    const hhInput = screen.getByLabelText(/Daily time hours \(HH\)/i) as HTMLInputElement;
    const mmInput = screen.getByLabelText(/Daily time minutes \(MM\)/i) as HTMLInputElement;
    expect(hhInput.value).toBe('01');
    expect(mmInput.value).toBe('30');
    expect(screen.getByText(':')).toBeInTheDocument();

    vi.spyOn(api, 'getTaskDetail').mockResolvedValue({
      task: {
        id: 'timer-t1',
        user_id: 'u1',
        name: 'CN Lab Study',
        description: 'Routing protocols',
        category: 'Academics',
        daily_hours: 1.5,
        estimated_minutes: 90,
        remaining_minutes: 90,
        start_date: '2026-12-22',
        deadline: '2026-12-23',
        priority: 3,
        status: 'pending',
        progress_percent: 0,
        timer_started_at: null,
        timer_elapsed_seconds: 0,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      },
      sessions: [],
      events: [],
      feedback: [],
      suggestions: [],
    });

    render(<TaskDetailModal taskId="timer-t1" onClose={() => {}} onUpdated={() => {}} />);
    expect(await screen.findByText(/Automatic Task Timer/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Start Timer/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Save Progress/i })).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/Current Progress/i)).not.toBeInTheDocument();
  });

  it('navigates previous and next weeks in WeeklyReportView via < and > buttons', async () => {
    const { ProgressPage } = await import('./features/progress/ProgressPage');
    const makeWeekly = (start: string, end: string, label: string, completedCount: number) => ({
      week_start: start,
      week_end: end,
      date_range_label: label,
      kpis: {
        tasks_completed: { count: completedCount, percent: completedCount ? 100 : 0 },
        tasks_pending: { count: 0, percent: 0 },
        tasks_delayed: { count: 0, percent: 0 },
        goal_progress: { percent: completedCount ? 100 : 0, delta_percent: 0 },
      },
      daily_completion: [],
      task_distribution: { total: completedCount, completed: completedCount, pending: 0, delayed: 0 },
      weekly_productivity_trend: [],
      key_insights: ['Test insight'],
      top_productive_time_slots: [
        { bucket: 'morning', label: 'Morning (6 AM - 12 PM)', completion_rate: 0, sample_count: 0 },
      ],
      learning_evidence: { enabled: true, evidence_count: 0, evidence_window_start: null },
      evaluation_metrics: {
        schedule_adherence: 0,
        task_overrun_rate: 0,
        task_completion_rate: completedCount ? 100 : 0,
        session_sample_count: 0,
      },
    });

    const weeklySpy = vi
      .spyOn(api, 'getWeeklyReport')
      .mockResolvedValueOnce(makeWeekly('2026-12-21', '2026-12-27', '21 Dec 2026 - 27 Dec 2026', 2))
      .mockResolvedValueOnce(makeWeekly('2026-12-14', '2026-12-20', '14 Dec 2026 - 20 Dec 2026', 1))
      .mockResolvedValueOnce(makeWeekly('2026-12-21', '2026-12-27', '21 Dec 2026 - 27 Dec 2026', 2))
      .mockResolvedValueOnce(makeWeekly('2026-12-28', '2027-01-03', '28 Dec 2026 - 03 Jan 2027', 3));

    vi.spyOn(api, 'getDailyReport').mockResolvedValue({
      date: '2026-12-22',
      tasks_total: 0,
      tasks_completed: 0,
      tasks_pending: 0,
      tasks_delayed: 0,
      sessions_planned: 0,
      sessions_completed: 0,
      sessions_skipped: 0,
      planned_minutes: 0,
      completed_minutes: 0,
      schedule_adherence: 0,
      task_overrun_rate: 0,
    });
    vi.spyOn(api, 'getCategoryReport').mockResolvedValue({
      from_date: '2026-12-01',
      to_date: '2026-12-31',
      total_tasks: 0,
      categories: [],
    });
    vi.spyOn(api, 'listTasks').mockResolvedValue({ count: 0, items: [] });

    render(<ProgressPage onInspectTask={() => {}} />);
    fireEvent.click(await screen.findByRole('button', { name: /Weekly Report/i }));

    expect(await screen.findByText(/21 Dec 2026 - 27 Dec 2026/i)).toBeInTheDocument();
    expect(screen.getByText('No data yet')).toBeInTheDocument();

    // Press < -> Previous Week
    fireEvent.click(screen.getByRole('button', { name: /Previous week/i }));
    expect(await screen.findByText(/14 Dec 2026 - 20 Dec 2026/i)).toBeInTheDocument();
    expect(screen.getByText('Previous Week')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /This Week/i })).toBeInTheDocument();

    // Press > -> back to Current Week, then > -> Next Week
    fireEvent.click(screen.getByRole('button', { name: /Next week/i }));
    expect(await screen.findByText(/21 Dec 2026 - 27 Dec 2026/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Next week/i }));
    expect(await screen.findByText(/28 Dec 2026 - 03 Jan 2027/i)).toBeInTheDocument();
    expect(screen.getByText('Next Week')).toBeInTheDocument();

    expect(weeklySpy).toHaveBeenCalledTimes(4);
  });

  it('renders mandatory NotificationGate for default and blocked states and enhanced Notification Settings', async () => {
    const { NotificationGate } = await import('./components/NotificationGate');
    const onGranted = vi.fn();
    const onPermChange = vi.fn();
    const onSignOut = vi.fn();

    const { rerender } = render(
      <NotificationGate
        permission="default"
        onGranted={onGranted}
        onPermissionChange={onPermChange}
        onSignOut={onSignOut}
      />
    );
    expect(screen.getByText(/Enable Notifications to Continue/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Enable Notifications/i })).toBeInTheDocument();

    rerender(
      <NotificationGate
        permission="denied"
        onGranted={onGranted}
        onPermissionChange={onPermChange}
        onSignOut={onSignOut}
      />
    );
    expect(screen.getByText(/Notifications Are Blocked/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Check Again After Enabling/i })).toBeInTheDocument();

    vi.spyOn(api, 'getAvailability').mockResolvedValue({ windows: [], fixed_commitments: [] });
    vi.spyOn(api, 'listPushSubscriptions').mockResolvedValue({ count: 2, items: [] });

    render(
      <AuthProvider>
        <ProfilePage onNotificationsChanged={() => {}} />
      </AuthProvider>
    );
    fireEvent.click(screen.getByRole('tab', { name: /Notifications/i }));
    expect(await screen.findByText(/2 active subscription/i)).toBeInTheDocument();
    expect(screen.getByText(/Vibrate on supported mobile devices/i)).toBeInTheDocument();
    expect(screen.getByText(/Keep urgent alerts on screen until dismissed/i)).toBeInTheDocument();
    expect(screen.getByText(/Alert Types/i)).toBeInTheDocument();
    expect(screen.getByText(/Notify Me For Categories/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Send Test Push Notification/i })).toBeInTheDocument();
  });
});
