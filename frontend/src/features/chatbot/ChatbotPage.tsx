import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  BarChart3,
  Bot,
  CheckSquare,
  ChevronLeft,
  ChevronRight,
  Database,
  MessageSquareText,
  Mic,
  MicOff,
  Palette,
  PencilLine,
  RefreshCw,
  RotateCcw,
  Send,
  Settings,
  SlidersHorizontal,
  Smile,
  Sparkles,
  Square,
  Trash2,
  UserCircle,
  Volume2,
  VolumeX,
  X,
} from 'lucide-react';
import { useAuth } from '../../app/AuthContext';
import { ProposalBanner } from '../../components/ProposalBanner';
import { api } from '../../services/api';
import type { ChatMessage, ScheduleProposal } from '../../types';

interface PendingConfirm {
  type: string;
  title: string;
  summary: string;
  [key: string]: unknown;
}

type EnglishVoiceOption =
  | 'en-US-GuyNeural'
  | 'en-US-AriaNeural'
  | 'en-IN-NeerjaNeural'
  | 'en-IN-PrabhatNeural'
  | 'en-GB-RyanNeural'
  | 'en-AU-WilliamNeural';

type StyleOption = 'balanced' | 'concise' | 'friendly' | 'coach';
type TextSizeOption = 'small' | 'medium' | 'large';
type SpeechRateOption = '-10%' | '+4%' | '+15%' | '+28%';
type SettingsSection =
  | 'menu'
  | 'avatar'
  | 'theme'
  | 'colors'
  | 'voice'
  | 'personality'
  | 'preferences'
  | 'instructions'
  | 'data';

interface AvatarOption {
  id: string;
  label: string;
  group: 'Classic' | 'Animals' | 'People';
  emoji?: string;
}

interface ThemeOption {
  id: string;
  label: string;
  surfaceBg: string;
  panelBg: string;
  botBubbleBg: string;
  botBubbleText: string;
  border: string;
  text: string;
  muted: string;
  tileBg: string;
}

interface ChatColorOption {
  id: string;
  label: string;
  userBubble: string;
  accent: string;
  accentSoft: string;
  avatarGrad: string;
}

interface TarsPrefs {
  avatarId: string;
  themeId: string;
  colorId: string;
  voice: EnglishVoiceOption;
  speechRate: SpeechRateOption;
  autoSendVoice: boolean;
  voiceReply: boolean;
  style: StyleOption;
  humorLevel: number;
  showSources: boolean;
  textSize: TextSizeOption;
  enterToSend: boolean;
  customInstructions: string;
}

const VOICE_OPTIONS: Array<{ value: EnglishVoiceOption; label: string; locale: string }> = [
  { value: 'en-US-GuyNeural', label: 'Guy (US English)', locale: 'en-US' },
  { value: 'en-US-AriaNeural', label: 'Aria (US Warm)', locale: 'en-US' },
  { value: 'en-IN-PrabhatNeural', label: 'Prabhat (India)', locale: 'en-IN' },
  { value: 'en-IN-NeerjaNeural', label: 'Neerja (India)', locale: 'en-IN' },
  { value: 'en-GB-RyanNeural', label: 'Ryan (UK English)', locale: 'en-GB' },
  { value: 'en-AU-WilliamNeural', label: 'William (AU English)', locale: 'en-AU' },
];

const SPEECH_RATE_OPTIONS: Array<{ value: SpeechRateOption; label: string }> = [
  { value: '-10%', label: '0.9x (Calm)' },
  { value: '+4%', label: '1.0x (Normal)' },
  { value: '+15%', label: '1.15x (Brisk)' },
  { value: '+28%', label: '1.3x (Fast)' },
];

const STYLE_OPTIONS: Array<{ value: StyleOption; label: string; desc: string }> = [
  { value: 'balanced', label: 'Balanced', desc: 'Clear, friendly, and natural' },
  { value: 'concise', label: 'Concise', desc: 'Short, direct answers only' },
  { value: 'friendly', label: 'Friendly', desc: 'Warm, upbeat, and casual' },
  { value: 'coach', label: 'Coach', desc: 'Motivating and action-focused' },
];

const AVATAR_OPTIONS: AvatarOption[] = [
  // Classic & Fantasy
  { id: 'robot', label: 'Robot', group: 'Classic' },
  { id: 'spark', label: 'Spark', group: 'Classic', emoji: '✨' },
  { id: 'astronaut', label: 'Astronaut', group: 'Classic', emoji: '🧑‍🚀' },
  { id: 'ninja', label: 'Ninja', group: 'Classic', emoji: '🥷' },
  { id: 'wizard', label: 'Wizard', group: 'Classic', emoji: '🧙' },
  { id: 'hero', label: 'Hero', group: 'Classic', emoji: '🦸' },
  // Animals
  { id: 'fox', label: 'Fox', group: 'Animals', emoji: '🦊' },
  { id: 'panda', label: 'Panda', group: 'Animals', emoji: '🐼' },
  { id: 'owl', label: 'Owl', group: 'Animals', emoji: '🦉' },
  { id: 'cat', label: 'Cat', group: 'Animals', emoji: '🐱' },
  { id: 'dog', label: 'Dog', group: 'Animals', emoji: '🐶' },
  { id: 'lion', label: 'Lion', group: 'Animals', emoji: '🦁' },
  { id: 'wolf', label: 'Wolf', group: 'Animals', emoji: '🐺' },
  { id: 'tiger', label: 'Tiger', group: 'Animals', emoji: '🐯' },
  { id: 'bear', label: 'Bear', group: 'Animals', emoji: '🐻' },
  { id: 'koala', label: 'Koala', group: 'Animals', emoji: '🐨' },
  { id: 'penguin', label: 'Penguin', group: 'Animals', emoji: '🐧' },
  { id: 'dolphin', label: 'Dolphin', group: 'Animals', emoji: '🐬' },
  { id: 'dragon', label: 'Dragon', group: 'Animals', emoji: '🐉' },
  { id: 'unicorn', label: 'Unicorn', group: 'Animals', emoji: '🦄' },
  // People
  { id: 'boy', label: 'Boy', group: 'People', emoji: '👦' },
  { id: 'girl', label: 'Girl', group: 'People', emoji: '👧' },
  { id: 'man', label: 'Man', group: 'People', emoji: '👨' },
  { id: 'woman', label: 'Woman', group: 'People', emoji: '👩' },
  { id: 'student', label: 'Student', group: 'People', emoji: '🧑‍🎓' },
  { id: 'dev', label: 'Developer', group: 'People', emoji: '🧑‍💻' },
  { id: 'beard', label: 'Beard Man', group: 'People', emoji: '🧔' },
  { id: 'hijab', label: 'Hijab Woman', group: 'People', emoji: '🧕' },
  { id: 'elderman', label: 'Elder Man', group: 'People', emoji: '👴' },
  { id: 'elderwoman', label: 'Elder Woman', group: 'People', emoji: '👵' },
];

const THEME_OPTIONS: ThemeOption[] = [
  { id: 'midnight', label: 'Midnight', surfaceBg: 'linear-gradient(180deg, #0f172a 0%, #111827 100%)', panelBg: '#1e293b', botBubbleBg: '#1e293b', botBubbleText: '#f8fafc', border: '#334155', text: '#f8fafc', muted: '#94a3b8', tileBg: 'rgba(30, 41, 59, 0.85)' },
  { id: 'ocean', label: 'Ocean', surfaceBg: 'linear-gradient(180deg, #042f2e 0%, #0f172a 100%)', panelBg: '#113a40', botBubbleBg: '#134e4a', botBubbleText: '#f0fdfa', border: '#1f6f78', text: '#f0fdfa', muted: '#99f6e4', tileBg: 'rgba(19, 78, 74, 0.55)' },
  { id: 'forest', label: 'Forest', surfaceBg: 'linear-gradient(180deg, #052e16 0%, #0f172a 100%)', panelBg: '#143823', botBubbleBg: '#14532d', botBubbleText: '#f0fdf4', border: '#22653d', text: '#f0fdf4', muted: '#bbf7d0', tileBg: 'rgba(20, 83, 45, 0.55)' },
  { id: 'sunset', label: 'Sunset', surfaceBg: 'linear-gradient(180deg, #2e1065 0%, #1f102e 100%)', panelBg: '#3b1d5e', botBubbleBg: '#3b1d5e', botBubbleText: '#fdf4ff', border: '#6d28d9', text: '#fdf4ff', muted: '#ddd6fe', tileBg: 'rgba(59, 29, 94, 0.65)' },
  { id: 'amoled', label: 'AMOLED', surfaceBg: '#000000', panelBg: '#111111', botBubbleBg: '#18181b', botBubbleText: '#fafafa', border: '#27272a', text: '#fafafa', muted: '#a1a1aa', tileBg: '#111111' },
  { id: 'daylight', label: 'Daylight', surfaceBg: 'linear-gradient(180deg, #f8fafc 0%, #eef2ff 100%)', panelBg: '#ffffff', botBubbleBg: '#ffffff', botBubbleText: '#0f172a', border: '#cbd5e1', text: '#0f172a', muted: '#475569', tileBg: '#ffffff' },
];

const COLOR_OPTIONS: ChatColorOption[] = [
  { id: 'blue', label: 'Electric Blue', userBubble: 'linear-gradient(135deg, #2563eb, #0ea5e9)', accent: '#38bdf8', accentSoft: 'rgba(56, 189, 248, 0.16)', avatarGrad: 'linear-gradient(135deg, #38bdf8, #6366f1)' },
  { id: 'violet', label: 'Violet Glow', userBubble: 'linear-gradient(135deg, #7c3aed, #a855f7)', accent: '#c084fc', accentSoft: 'rgba(192, 132, 252, 0.16)', avatarGrad: 'linear-gradient(135deg, #8b5cf6, #ec4899)' },
  { id: 'emerald', label: 'Emerald Mint', userBubble: 'linear-gradient(135deg, #059669, #10b981)', accent: '#34d399', accentSoft: 'rgba(52, 211, 153, 0.16)', avatarGrad: 'linear-gradient(135deg, #10b981, #06b6d4)' },
  { id: 'amber', label: 'Amber Sunset', userBubble: 'linear-gradient(135deg, #d97706, #f59e0b)', accent: '#fbbf24', accentSoft: 'rgba(251, 191, 36, 0.18)', avatarGrad: 'linear-gradient(135deg, #f59e0b, #ef4444)' },
  { id: 'rose', label: 'Rose Coral', userBubble: 'linear-gradient(135deg, #e11d48, #fb7185)', accent: '#fb7185', accentSoft: 'rgba(251, 113, 133, 0.16)', avatarGrad: 'linear-gradient(135deg, #f43f5e, #f97316)' },
  { id: 'cyan', label: 'Cyan Frost', userBubble: 'linear-gradient(135deg, #0891b2, #22d3ee)', accent: '#22d3ee', accentSoft: 'rgba(34, 211, 238, 0.16)', avatarGrad: 'linear-gradient(135deg, #06b6d4, #3b82f6)' },
];

const QUICK_ACTIONS = [
  { label: 'Show my weekly progress', icon: BarChart3 },
  { label: 'Update my study schedule', icon: PencilLine },
  { label: 'Reschedule a task', icon: RefreshCw },
  { label: 'Give me a productivity summary', icon: CheckSquare },
];

const DEFAULT_PREFS: TarsPrefs = {
  avatarId: 'robot',
  themeId: 'midnight',
  colorId: 'blue',
  voice: 'en-US-GuyNeural',
  speechRate: '+4%',
  autoSendVoice: true,
  voiceReply: true,
  style: 'balanced',
  humorLevel: 75,
  showSources: true,
  textSize: 'medium',
  enterToSend: true,
  customInstructions: '',
};

const TEXT_SIZE_MAP: Record<TextSizeOption, string> = {
  small: '0.84rem',
  medium: '0.92rem',
  large: '1.03rem',
};

function loadPrefs(userId?: string | null): TarsPrefs {
  if (!userId) return DEFAULT_PREFS;
  try {
    const raw = localStorage.getItem(`al_tars_prefs_${userId}`);
    if (!raw) return DEFAULT_PREFS;
    const p = JSON.parse(raw) as Partial<TarsPrefs>;
    return {
      avatarId: AVATAR_OPTIONS.some((a) => a.id === p.avatarId) ? String(p.avatarId) : DEFAULT_PREFS.avatarId,
      themeId: THEME_OPTIONS.some((t) => t.id === p.themeId) ? String(p.themeId) : DEFAULT_PREFS.themeId,
      colorId: COLOR_OPTIONS.some((c) => c.id === p.colorId) ? String(p.colorId) : DEFAULT_PREFS.colorId,
      voice: VOICE_OPTIONS.some((v) => v.value === p.voice) ? (p.voice as EnglishVoiceOption) : DEFAULT_PREFS.voice,
      speechRate: SPEECH_RATE_OPTIONS.some((r) => r.value === p.speechRate) ? (p.speechRate as SpeechRateOption) : DEFAULT_PREFS.speechRate,
      autoSendVoice: typeof p.autoSendVoice === 'boolean' ? p.autoSendVoice : DEFAULT_PREFS.autoSendVoice,
      voiceReply: typeof p.voiceReply === 'boolean' ? p.voiceReply : DEFAULT_PREFS.voiceReply,
      style: STYLE_OPTIONS.some((s) => s.value === p.style) ? (p.style as StyleOption) : DEFAULT_PREFS.style,
      humorLevel: typeof p.humorLevel === 'number' ? p.humorLevel : DEFAULT_PREFS.humorLevel,
      showSources: typeof p.showSources === 'boolean' ? p.showSources : DEFAULT_PREFS.showSources,
      textSize: p.textSize && p.textSize in TEXT_SIZE_MAP ? p.textSize : DEFAULT_PREFS.textSize,
      enterToSend: typeof p.enterToSend === 'boolean' ? p.enterToSend : DEFAULT_PREFS.enterToSend,
      customInstructions: typeof p.customInstructions === 'string' ? p.customInstructions.slice(0, 400) : '',
    };
  } catch {
    return DEFAULT_PREFS;
  }
}

function savePrefs(userId: string | null | undefined, prefs: TarsPrefs): void {
  if (!userId) return;
  try {
    localStorage.setItem(`al_tars_prefs_${userId}`, JSON.stringify(prefs));
  } catch {
    // ignore
  }
}

function pickBestBrowserVoice(voices: SpeechSynthesisVoice[], locale: string): SpeechSynthesisVoice | undefined {
  if (!voices.length) return undefined;
  return (
    voices.find((v) => v.lang.toLowerCase() === locale.toLowerCase()) ||
    voices.find((v) => v.lang.toLowerCase() === 'en-in') ||
    voices.find((v) => v.lang.toLowerCase().startsWith('en')) ||
    voices[0]
  );
}

export const ChatbotPage: React.FC = () => {
  const { isOnline, userId, profile, refreshProfile } = useAuth();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [prefs, setPrefs] = useState<TarsPrefs>(() => loadPrefs(userId));
  const [showSettings, setShowSettings] = useState(false);
  const [settingsSection, setSettingsSection] = useState<SettingsSection>('menu');
  const [listening, setListening] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [ttsAvailable, setTtsAvailable] = useState<boolean>(false);
  const [serverSttAvailable, setServerSttAvailable] = useState<boolean>(true);
  const [micNote, setMicNote] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [pendingConfirm, setPendingConfirm] = useState<PendingConfirm | null>(null);
  const [proposal, setProposal] = useState<ScheduleProposal | null>(null);
  const [error, setError] = useState<string | null>(null);

  const endRef = useRef<HTMLDivElement | null>(null);
  const recognitionRef = useRef<any>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const vadTimerRef = useRef<number | null>(null);
  const recordStartRef = useRef<number>(0);
  const chunksRef = useRef<Blob[]>([]);
  const transcriptRef = useRef<string>('');
  const audioElRef = useRef<HTMLAudioElement | null>(null);
  const audioUrlRef = useRef<string | null>(null);
  const playbackCtxRef = useRef<AudioContext | null>(null);
  const bufferSourceRef = useRef<AudioBufferSourceNode | null>(null);
  const ttsAbortRef = useRef<AbortController | null>(null);
  const sendMessageRef = useRef<(text: string, confirmAction?: PendingConfirm, fromVoice?: boolean) => Promise<void>>(async () => {});
  const prefsRef = useRef<TarsPrefs>(prefs);
  const autoSendRef = useRef<boolean>(prefs.autoSendVoice);
  const voicesRef = useRef<SpeechSynthesisVoice[]>([]);

  useEffect(() => {
    const loaded = loadPrefs(userId);
    prefsRef.current = loaded;
    setPrefs(loaded);
  }, [userId]);

  useEffect(() => {
    prefsRef.current = prefs;
    autoSendRef.current = prefs.autoSendVoice;
  }, [prefs]);

  const updatePrefs = (patch: Partial<TarsPrefs>) => {
    const next = { ...prefsRef.current, ...patch };
    prefsRef.current = next;
    autoSendRef.current = next.autoSendVoice;
    savePrefs(userId, next);
    setPrefs(next);
  };

  const activeAvatar = AVATAR_OPTIONS.find((a) => a.id === prefs.avatarId) || AVATAR_OPTIONS[0];
  const activeTheme = THEME_OPTIONS.find((t) => t.id === prefs.themeId) || THEME_OPTIONS[0];
  const activeColor = COLOR_OPTIONS.find((c) => c.id === prefs.colorId) || COLOR_OPTIONS[0];
  const activeVoice = VOICE_OPTIONS.find((v) => v.value === prefs.voice) || VOICE_OPTIONS[0];
  const activeStyle = STYLE_OPTIONS.find((s) => s.value === prefs.style) || STYLE_OPTIONS[0];

  const unlockPlayback = useCallback(() => {
    try {
      const AudioCtx =
        window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      if (AudioCtx) {
        if (!playbackCtxRef.current || playbackCtxRef.current.state === 'closed') {
          playbackCtxRef.current = new AudioCtx();
        }
        if (playbackCtxRef.current.state === 'suspended') {
          void playbackCtxRef.current.resume().catch(() => {});
        }
      }
      if (!audioElRef.current) {
        audioElRef.current = new Audio();
      }
      window.speechSynthesis?.resume?.();
    } catch {
      // ignore
    }
  }, []);

  const stopSpeaking = useCallback(() => {
    if (ttsAbortRef.current) {
      ttsAbortRef.current.abort();
      ttsAbortRef.current = null;
    }
    if (bufferSourceRef.current) {
      try {
        bufferSourceRef.current.stop();
        bufferSourceRef.current.disconnect();
      } catch {
        // ignore
      }
      bufferSourceRef.current = null;
    }
    if (audioElRef.current) {
      try {
        audioElRef.current.pause();
        audioElRef.current.currentTime = 0;
      } catch {
        // ignore
      }
    }
    if (audioUrlRef.current) {
      URL.revokeObjectURL(audioUrlRef.current);
      audioUrlRef.current = null;
    }
    try {
      window.speechSynthesis?.cancel();
    } catch {
      // ignore
    }
    setSpeaking(false);
  }, []);

  const stopAudioMonitoring = useCallback(() => {
    if (vadTimerRef.current !== null) {
      window.clearInterval(vadTimerRef.current);
      vadTimerRef.current = null;
    }
    if (audioCtxRef.current) {
      void audioCtxRef.current.close().catch(() => {});
      audioCtxRef.current = null;
    }
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((t) => t.stop());
      mediaStreamRef.current = null;
    }
  }, []);

  useEffect(() => {
    if (!('speechSynthesis' in window)) return;
    const loadVoices = () => {
      voicesRef.current = window.speechSynthesis.getVoices();
    };
    loadVoices();
    window.speechSynthesis.addEventListener?.('voiceschanged', loadVoices);
    return () => {
      window.speechSynthesis.removeEventListener?.('voiceschanged', loadVoices);
      stopSpeaking();
    };
  }, [stopSpeaking]);

  useEffect(() => {
    return () => {
      try {
        recognitionRef.current?.stop();
      } catch {
        // ignore
      }
      try {
        if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
          mediaRecorderRef.current.stop();
        }
      } catch {
        // ignore
      }
      stopAudioMonitoring();
      stopSpeaking();
    };
  }, [stopAudioMonitoring, stopSpeaking]);

  useEffect(() => {
    if (!isOnline) return;
    api
      .getChatHistory()
      .then((res) => {
        setMessages(res.messages);
        setTtsAvailable(Boolean(res.tts_available));
        setServerSttAvailable(Boolean(res.whisper_available));
      })
      .catch(() => {});
  }, [isOnline]);

  useEffect(() => {
    endRef.current?.scrollIntoView?.({ behavior: 'smooth' });
  }, [messages, pendingConfirm, proposal]);

  const speakWithBrowserFallback = useCallback(
    (text: string, overrideVoice?: EnglishVoiceOption, overrideRate?: SpeechRateOption) => {
      if (!('speechSynthesis' in window) || !text.trim()) {
        setSpeaking(false);
        return;
      }
      try {
        const cur = prefsRef.current;
        const vId = overrideVoice || cur.voice;
        const rVal = overrideRate || cur.speechRate;
        const vObj = VOICE_OPTIONS.find((v) => v.value === vId) || VOICE_OPTIONS[0];
        window.speechSynthesis.cancel();
        window.speechSynthesis.resume();
        const locale = vObj.locale || 'en-US';
        const u = new SpeechSynthesisUtterance(text);
        u.lang = locale;
        const voices = voicesRef.current.length ? voicesRef.current : window.speechSynthesis.getVoices();
        const matched = pickBestBrowserVoice(voices, locale);
        if (matched) u.voice = matched;
        u.rate = rVal === '-10%' ? 0.9 : rVal === '+15%' ? 1.15 : rVal === '+28%' ? 1.3 : 1.02;
        u.onstart = () => setSpeaking(true);
        u.onend = () => setSpeaking(false);
        u.onerror = () => setSpeaking(false);
        window.speechSynthesis.speak(u);
      } catch {
        setSpeaking(false);
      }
    },
    []
  );

  const speak = useCallback(
    async (text: string, force = false, overrideVoice?: EnglishVoiceOption, overrideRate?: SpeechRateOption) => {
      const cur = prefsRef.current;
      if ((!cur.voiceReply && !force) || !text.trim()) return;
      const chosenVoice = overrideVoice || cur.voice;
      const chosenRate = overrideRate || cur.speechRate;
      stopSpeaking();
      const ac = new AbortController();
      ttsAbortRef.current = ac;

      if (isOnline && ttsAvailable) {
        try {
          setSpeaking(true);
          setMicNote('TARS is preparing voice reply...');
          const blob = await api.synthesizeSpeech(text, chosenVoice, chosenRate);
          if (ac.signal.aborted) return;

          const ctx = playbackCtxRef.current;
          if (ctx && ctx.state !== 'closed' && blob.size > 0) {
            try {
              if (ctx.state === 'suspended') await ctx.resume();
              const arrayBuf = await blob.arrayBuffer();
              if (ac.signal.aborted) return;
              const decoded = await ctx.decodeAudioData(arrayBuf.slice(0));
              if (ac.signal.aborted) return;
              const src = ctx.createBufferSource();
              src.buffer = decoded;
              src.connect(ctx.destination);
              bufferSourceRef.current = src;
              setMicNote('TARS is speaking...');
              src.onended = () => {
                if (bufferSourceRef.current === src) {
                  bufferSourceRef.current = null;
                  setSpeaking(false);
                  setMicNote(null);
                }
              };
              src.start(0);
              return;
            } catch {
              // fallback to HTMLAudio
            }
          }

          const url = URL.createObjectURL(blob);
          audioUrlRef.current = url;
          const audio = audioElRef.current || new Audio();
          audioElRef.current = audio;
          audio.src = url;
          audio.volume = 1.0;
          audio.onended = () => {
            setMicNote(null);
            stopSpeaking();
          };
          audio.onerror = () => {
            stopSpeaking();
            speakWithBrowserFallback(text, chosenVoice, chosenRate);
          };
          setMicNote('TARS is speaking...');
          await audio.play();
          return;
        } catch (err) {
          if (ac.signal.aborted) return;
          stopSpeaking();
          const msg = err instanceof Error ? err.message : '';
          if (msg.toLowerCase().includes('play')) {
            setMicNote('Click the speaker icon on a message to allow audio playback.');
          }
        }
      }
      setMicNote(null);
      speakWithBrowserFallback(text, chosenVoice, chosenRate);
    },
    [isOnline, ttsAvailable, stopSpeaking, speakWithBrowserFallback]
  );

  const sendMessage = useCallback(
    async (textToSend: string, confirmAction?: PendingConfirm, fromVoice = false) => {
      const trimmed = textToSend.trim();
      if (!trimmed) return;
      if (!isOnline) {
        setError('You are offline. TARS needs a connection; your cached tasks stay viewable.');
        return;
      }
      unlockPlayback();
      stopSpeaking();
      const optimisticUserMsg: ChatMessage = {
        id: `temp-${crypto.randomUUID()}`,
        role: 'user',
        content: trimmed,
        detected_language: 'en',
        created_at: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, optimisticUserMsg]);
      if (!confirmAction) setInput('');
      setSending(true);
      setError(null);
      try {
        const cur = prefsRef.current;
        const res = await api.sendChatMessage({
          message: trimmed,
          language: 'en',
          confirm_action: confirmAction,
          style: cur.style,
          humor_level: cur.humorLevel,
          custom_instructions: cur.customInstructions || undefined,
        });
        setMessages((prev) => [
          ...prev.map((m) => (m.id === optimisticUserMsg.id ? { ...m, detected_language: 'en' as const } : m)),
          { ...res.message, sources: res.sources },
        ]);
        setPendingConfirm(res.pending_confirmation);
        if (res.proposal) setProposal(res.proposal);
        if (fromVoice && prefsRef.current.voiceReply) {
          void speak(res.message.content, true);
        }
        if (confirmAction || res.intent === 'MODIFY_TIMETABLE' || res.intent === 'MODIFY_TASK' || res.intent === 'DELETE_TASK') {
          void refreshProfile();
        }
      } catch (err) {
        setMessages((prev) => prev.filter((m) => m.id !== optimisticUserMsg.id));
        if (!confirmAction) setInput(trimmed);
        setError(err instanceof Error ? err.message : 'Unable to reach TARS.');
      } finally {
        setSending(false);
      }
    },
    [isOnline, speak, stopSpeaking, unlockPlayback, refreshProfile]
  );

  useEffect(() => {
    sendMessageRef.current = sendMessage;
  }, [sendMessage]);

  const startBrowserSpeechFallback = () => {
    const SpeechRec =
      (window as unknown as { SpeechRecognition?: new () => any; webkitSpeechRecognition?: new () => any })
        .SpeechRecognition ||
      (window as unknown as { webkitSpeechRecognition?: new () => any }).webkitSpeechRecognition;
    if (!SpeechRec) {
      setMicNote('Voice input is unavailable in this browser. Type your message instead.');
      return;
    }
    try {
      const recognition = new SpeechRec();
      recognitionRef.current = recognition;
      const curVoice = VOICE_OPTIONS.find((v) => v.value === prefsRef.current.voice) || VOICE_OPTIONS[0];
      recognition.lang = curVoice.locale || 'en-IN';
      recognition.continuous = false;
      recognition.interimResults = true;
      transcriptRef.current = '';
      setListening(true);
      setMicNote('Listening... speak naturally to TARS');
      recognition.onresult = (event: any) => {
        let str = '';
        for (let i = 0; i < event.results.length; i += 1) str += event.results[i]?.[0]?.transcript || '';
        transcriptRef.current = str.trim();
        setInput(transcriptRef.current);
      };
      recognition.onerror = (ev: any) => {
        const code = String(ev?.error || '');
        if (code === 'not-allowed' || code === 'service-not-allowed') {
          setMicNote('Microphone blocked — allow mic permission in browser settings.');
        } else if (code === 'no-speech') {
          setMicNote('Didn’t catch that — tap the mic and speak clearly.');
        } else if (code === 'network') {
          setMicNote('Browser speech service unavailable — check internet or type directly.');
        } else {
          setMicNote('Mic error — check microphone permission or type directly.');
        }
      };
      recognition.onend = () => {
        setListening(false);
        recognitionRef.current = null;
        const spoken = transcriptRef.current.trim();
        if (spoken && autoSendRef.current) {
          setMicNote(`Heard: "${spoken}"`);
          void sendMessageRef.current(spoken, undefined, true);
        }
      };
      recognition.start();
    } catch {
      setListening(false);
      setMicNote('Could not start microphone.');
    }
  };

  const handleVoiceInput = async () => {
    setMicNote(null);
    setError(null);
    unlockPlayback();
    stopSpeaking();
    if (transcribing) return;

    if (listening) {
      if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
        mediaRecorderRef.current.stop();
        return;
      }
      if (recognitionRef.current) {
        try {
          recognitionRef.current.stop();
        } catch {
          setListening(false);
        }
        return;
      }
    }

    const hasBrowserSpeech = Boolean(
      (window as unknown as { SpeechRecognition?: unknown; webkitSpeechRecognition?: unknown }).SpeechRecognition ||
        (window as unknown as { webkitSpeechRecognition?: unknown }).webkitSpeechRecognition
    );
    const canRecordLocal =
      isOnline &&
      serverSttAvailable &&
      typeof MediaRecorder !== 'undefined' &&
      Boolean(navigator.mediaDevices?.getUserMedia);
    if (!canRecordLocal) {
      if (hasBrowserSpeech) {
        startBrowserSpeechFallback();
      } else {
        setMicNote('Voice input is not supported in this browser. Type your message instead.');
      }
      return;
    }

    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
    } catch {
      setMicNote('Microphone blocked — allow mic permission in browser settings.');
      return;
    }

    mediaStreamRef.current = stream;
    chunksRef.current = [];
    const preferredTypes = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/mp4'];
    const mimeType = preferredTypes.find((t) => MediaRecorder.isTypeSupported?.(t)) || '';
    const ext = mimeType.includes('ogg') ? 'ogg' : mimeType.includes('mp4') ? 'mp4' : 'webm';

    let recorder: MediaRecorder;
    try {
      recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
    } catch {
      stopAudioMonitoring();
      startBrowserSpeechFallback();
      return;
    }

    mediaRecorderRef.current = recorder;
    recordStartRef.current = Date.now();
    setListening(true);
    setMicNote('Listening... pause to send or tap mic to stop');

    recorder.ondataavailable = (ev) => {
      if (ev.data && ev.data.size > 0) chunksRef.current.push(ev.data);
    };

    recorder.onstop = async () => {
      setListening(false);
      mediaRecorderRef.current = null;
      const recordedBlob = new Blob(chunksRef.current, { type: mimeType || 'audio/webm' });
      chunksRef.current = [];
      stopAudioMonitoring();

      if (recordedBlob.size < 250) {
        setMicNote('Recording too short — tap the mic and speak clearly.');
        return;
      }
      setTranscribing(true);
      setMicNote('TARS is transcribing...');
      try {
        const res = await api.transcribeAudio(recordedBlob, 'en', `speech.${ext}`);
        const text = (res.text || '').trim();
        if (!text) {
          setMicNote('Didn’t catch that clearly — try speaking a bit closer.');
          return;
        }
        setInput(text);
        if (autoSendRef.current) {
          setMicNote(`Heard: "${text}"`);
          await sendMessageRef.current(text, undefined, true);
        } else {
          setMicNote('Transcribed — review or hit Send.');
        }
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Transcription failed.';
        if (/GROQ_API_KEY|faster-whisper|not configured/i.test(msg)) {
          setServerSttAvailable(false);
          setMicNote('Switched to browser voice mode — tap the mic again to speak!');
        } else {
          setMicNote(msg);
        }
      } finally {
        setTranscribing(false);
      }
    };

    try {
      const AudioCtx =
        window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      const ctx = new AudioCtx();
      audioCtxRef.current = ctx;
      const source = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 512;
      source.connect(analyser);
      const dataArr = new Uint8Array(analyser.fftSize);
      let heardSpeech = false;
      let silenceMs = 0;

      vadTimerRef.current = window.setInterval(() => {
        if (!mediaRecorderRef.current || mediaRecorderRef.current.state !== 'recording') return;
        analyser.getByteTimeDomainData(dataArr);
        let sumSq = 0;
        for (let i = 0; i < dataArr.length; i += 1) {
          const v = (dataArr[i] - 128) / 128;
          sumSq += v * v;
        }
        const rms = Math.sqrt(sumSq / dataArr.length);
        const elapsedSec = Math.floor((Date.now() - recordStartRef.current) / 1000);
        if (rms > 0.015) {
          heardSpeech = true;
          silenceMs = 0;
        } else if (heardSpeech) {
          silenceMs += 150;
        }
        setMicNote(
          heardSpeech ? `Listening (${elapsedSec}s)... pause or tap mic to send` : `Listening (${elapsedSec}s)... speak now`
        );
        if ((heardSpeech && silenceMs >= 950) || elapsedSec >= 20) mediaRecorderRef.current?.stop();
      }, 150);
    } catch {
      // manual stop
    }

    recorder.start(250);
  };

  const handleClearChat = async () => {
    stopSpeaking();
    setPendingConfirm(null);
    setProposal(null);
    setMessages([]);
    if (isOnline) await api.clearChatHistory().catch(() => {});
    setMicNote('Chat cleared.');
  };

  const handleResetSettings = () => {
    setPrefs(DEFAULT_PREFS);
    savePrefs(userId, DEFAULT_PREFS);
    setMicNote('TARS settings reset to defaults.');
  };

  const handleApproveProposal = async (proposalId: string) => {
    try {
      await api.approveProposal(proposalId);
      setProposal(null);
      await refreshProfile();
      const doneText = 'Approved! Your new schedule is now live on your timetable.';
      setMessages((prev) => [
        ...prev,
        { id: crypto.randomUUID(), role: 'assistant', content: doneText, detected_language: 'en', created_at: new Date().toISOString() },
      ]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Approval failed.');
    }
  };

  const handleRejectProposal = async (proposalId: string) => {
    await api.rejectProposal(proposalId);
    setProposal(null);
  };

  const renderAvatar = (size: number) =>
    activeAvatar.emoji ? (
      <span style={{ fontSize: size * 0.56, lineHeight: 1 }} role="img" aria-label={activeAvatar.label}>
        {activeAvatar.emoji}
      </span>
    ) : (
      <Bot size={size * 0.56} color="#ffffff" />
    );

  const toggleSettings = () => {
    setShowSettings((open) => {
      if (!open) setSettingsSection('menu');
      return !open;
    });
  };

  const firstName = (profile?.full_name || '').trim().split(/\s+/)[0] || '';

  const settingsMenuItems: Array<{
    id: SettingsSection;
    label: string;
    value: string;
    icon: React.ComponentType<{ size?: number | string; color?: string }>;
  }> = [
    { id: 'avatar', label: 'Avatar', value: activeAvatar.emoji ? `${activeAvatar.emoji} ${activeAvatar.label}` : activeAvatar.label, icon: UserCircle },
    { id: 'theme', label: 'Theme', value: activeTheme.label, icon: Palette },
    { id: 'colors', label: 'Chat Colors', value: activeColor.label, icon: Sparkles },
    { id: 'voice', label: 'Voice & Accent', value: activeVoice.label, icon: Volume2 },
    { id: 'personality', label: 'Personality & Style', value: `${activeStyle.label} • Humor ${prefs.humorLevel}%`, icon: Smile },
    { id: 'preferences', label: 'Chat Preferences', value: `${prefs.textSize} text`, icon: SlidersHorizontal },
    { id: 'instructions', label: 'Custom Instructions', value: prefs.customInstructions ? 'Active' : 'None', icon: MessageSquareText },
    { id: 'data', label: 'Data & Storage', value: 'Auto-clear on logout', icon: Database },
  ];

  const sectionTitleMap: Record<SettingsSection, string> = {
    menu: 'Settings',
    avatar: 'Avatar',
    theme: 'Theme',
    colors: 'Chat Colors',
    voice: 'Voice & Accent',
    personality: 'Personality & Style',
    preferences: 'Chat Preferences',
    instructions: 'Custom Instructions',
    data: 'Data & Storage',
  };

  return (
    <div
      className="chatbot-surface"
      aria-label="TARS AI Assistant"
      style={{ background: activeTheme.surfaceBg, color: activeTheme.text, borderColor: activeTheme.border }}
    >
      {/* Clean Minimal Top Bar (no Online / model status clutter!) */}
      <div style={{ display: 'flex', justifyContent: 'flex-end', alignItems: 'center', gap: 6 }}>
        {speaking && (
          <button
            type="button"
            className="btn btn-sm"
            style={{ background: '#dc2626', color: '#fff', borderColor: '#dc2626' }}
            onClick={stopSpeaking}
            aria-label="Stop speaking"
            title="Stop speaking"
          >
            <Square size={13} />
          </button>
        )}

        <button
          type="button"
          className="btn btn-sm"
          style={{
            background: activeTheme.panelBg,
            color: prefs.voiceReply ? activeColor.accent : activeTheme.muted,
            borderColor: activeTheme.border,
          }}
          onClick={() => {
            if (prefs.voiceReply) stopSpeaking();
            updatePrefs({ voiceReply: !prefs.voiceReply });
          }}
          title={prefs.voiceReply ? 'Voice reply on voice input: ON' : 'Voice reply on voice input: OFF'}
          aria-label="Toggle voice reply"
        >
          {prefs.voiceReply ? <Volume2 size={15} /> : <VolumeX size={15} />}
        </button>

        <button
          type="button"
          className="btn btn-sm"
          style={{
            background: showSettings ? activeColor.accentSoft : activeTheme.panelBg,
            color: showSettings ? activeColor.accent : activeTheme.text,
            borderColor: showSettings ? activeColor.accent : activeTheme.border,
            display: 'inline-flex',
            alignItems: 'center',
            gap: 5,
          }}
          onClick={toggleSettings}
          aria-label="TARS settings"
        >
          {showSettings ? <X size={15} /> : <Settings size={15} />}
          <span style={{ fontSize: '0.8rem' }}>Settings</span>
        </button>
      </div>

      {/* Nested Drill-Down Settings Panel (ChatGPT / Claude style) */}
      {showSettings && (
        <div
          aria-label="TARS customization settings"
          style={{
            background: activeTheme.panelBg,
            border: `1px solid ${activeTheme.border}`,
            borderRadius: 14,
            padding: 12,
            marginTop: 10,
            display: 'grid',
            gap: 10,
          }}
        >
          {/* Sub-panel header with Back button */}
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', paddingBottom: 6, borderBottom: `1px solid ${activeTheme.border}` }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              {settingsSection !== 'menu' && (
                <button
                  type="button"
                  onClick={() => setSettingsSection('menu')}
                  aria-label="Back to settings"
                  style={{
                    background: 'transparent',
                    border: 'none',
                    color: activeColor.accent,
                    cursor: 'pointer',
                    padding: '2px 4px',
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 2,
                    fontSize: '0.82rem',
                    fontWeight: 600,
                  }}
                >
                  <ChevronLeft size={16} />
                  Back
                </button>
              )}
              <strong style={{ fontSize: '0.92rem', color: activeTheme.text }}>{sectionTitleMap[settingsSection]}</strong>
            </div>
            <button
              type="button"
              onClick={() => setShowSettings(false)}
              aria-label="Close settings"
              style={{ background: 'transparent', border: 'none', color: activeTheme.muted, cursor: 'pointer', padding: 2 }}
            >
              <X size={16} />
            </button>
          </div>

          {/* Root Category List */}
          {settingsSection === 'menu' && (
            <div style={{ display: 'grid', gap: 4 }}>
              {settingsMenuItems.map((item) => {
                const Icon = item.icon;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setSettingsSection(item.id)}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      padding: '10px 10px',
                      borderRadius: 10,
                      border: 'none',
                      background: 'transparent',
                      color: activeTheme.text,
                      cursor: 'pointer',
                      textAlign: 'left',
                    }}
                  >
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 10, fontSize: '0.88rem', fontWeight: 600 }}>
                      <Icon size={17} color={activeColor.accent} />
                      {item.label}
                    </span>
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: '0.78rem', color: activeTheme.muted }}>
                      {item.value}
                      <ChevronRight size={16} />
                    </span>
                  </button>
                );
              })}
            </div>
          )}

          {/* Avatar Picker Sub-panel */}
          {settingsSection === 'avatar' && (
            <div style={{ display: 'grid', gap: 10, maxHeight: 280, overflowY: 'auto', paddingRight: 2 }}>
              {(['Classic', 'Animals', 'People'] as const).map((grp) => (
                <div key={grp}>
                  <div style={{ fontSize: '0.72rem', fontWeight: 700, color: activeTheme.muted, marginBottom: 6, textTransform: 'uppercase' }}>
                    {grp}
                  </div>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                    {AVATAR_OPTIONS.filter((a) => a.group === grp).map((av) => {
                      const selected = prefs.avatarId === av.id;
                      return (
                        <button
                          key={av.id}
                          type="button"
                          onClick={() => updatePrefs({ avatarId: av.id })}
                          style={{
                            display: 'inline-flex',
                            alignItems: 'center',
                            gap: 5,
                            padding: '6px 10px',
                            borderRadius: 10,
                            border: `1.5px solid ${selected ? activeColor.accent : activeTheme.border}`,
                            background: selected ? activeColor.accentSoft : 'transparent',
                            color: activeTheme.text,
                            fontSize: '0.8rem',
                            cursor: 'pointer',
                          }}
                        >
                          {av.emoji ? <span>{av.emoji}</span> : <Bot size={14} />}
                          <span>{av.label}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Theme Sub-panel */}
          {settingsSection === 'theme' && (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(120px, 1fr))', gap: 8 }}>
              {THEME_OPTIONS.map((th) => {
                const selected = prefs.themeId === th.id;
                return (
                  <button
                    key={th.id}
                    type="button"
                    onClick={() => updatePrefs({ themeId: th.id })}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: 8,
                      padding: '10px 12px',
                      borderRadius: 10,
                      border: `1.5px solid ${selected ? activeColor.accent : activeTheme.border}`,
                      background: selected ? activeColor.accentSoft : 'transparent',
                      color: activeTheme.text,
                      fontSize: '0.82rem',
                      fontWeight: 600,
                      cursor: 'pointer',
                    }}
                  >
                    <span style={{ width: 16, height: 16, borderRadius: '50%', background: th.surfaceBg, border: '1px solid rgba(148,163,184,0.6)', flexShrink: 0 }} />
                    {th.label}
                  </button>
                );
              })}
            </div>
          )}

          {/* Chat Colors Sub-panel */}
          {settingsSection === 'colors' && (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(135px, 1fr))', gap: 8 }}>
              {COLOR_OPTIONS.map((col) => {
                const selected = prefs.colorId === col.id;
                return (
                  <button
                    key={col.id}
                    type="button"
                    onClick={() => updatePrefs({ colorId: col.id })}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: 8,
                      padding: '10px 12px',
                      borderRadius: 10,
                      border: `1.5px solid ${selected ? col.accent : activeTheme.border}`,
                      background: selected ? col.accentSoft : 'transparent',
                      color: activeTheme.text,
                      fontSize: '0.82rem',
                      fontWeight: 600,
                      cursor: 'pointer',
                    }}
                  >
                    <span style={{ width: 16, height: 16, borderRadius: '50%', background: col.userBubble, flexShrink: 0 }} />
                    {col.label}
                  </button>
                );
              })}
            </div>
          )}

          {/* Voice & Accent Sub-panel */}
          {settingsSection === 'voice' && (
            <div style={{ display: 'grid', gap: 10 }}>
              <label style={{ display: 'grid', gap: 4, fontSize: '0.82rem' }}>
                <span style={{ color: activeTheme.muted, fontWeight: 600 }}>Speaking Voice &amp; Accent</span>
                <select
                  aria-label="TARS English voice accent"
                  value={prefs.voice}
                  onChange={(e) => {
                    const nextVoice = e.target.value as EnglishVoiceOption;
                    updatePrefs({ voice: nextVoice });
                    unlockPlayback();
                    stopSpeaking();
                    void speak('Hi, this is my updated voice!', true, nextVoice, prefsRef.current.speechRate);
                  }}
                  style={{ background: activeTheme.botBubbleBg, color: activeTheme.text, border: `1px solid ${activeTheme.border}`, borderRadius: 8, padding: '8px 10px', fontSize: '0.86rem' }}
                >
                  {VOICE_OPTIONS.map((v) => (
                    <option key={v.value} value={v.value}>
                      {v.label}
                    </option>
                  ))}
                </select>
              </label>

              <label style={{ display: 'grid', gap: 4, fontSize: '0.82rem' }}>
                <span style={{ color: activeTheme.muted, fontWeight: 600 }}>Speech Speed</span>
                <select
                  aria-label="Speech speed"
                  value={prefs.speechRate}
                  onChange={(e) => {
                    const nextRate = e.target.value as SpeechRateOption;
                    updatePrefs({ speechRate: nextRate });
                    unlockPlayback();
                    stopSpeaking();
                    void speak('Speech speed updated!', true, prefsRef.current.voice, nextRate);
                  }}
                  style={{ background: activeTheme.botBubbleBg, color: activeTheme.text, border: `1px solid ${activeTheme.border}`, borderRadius: 8, padding: '8px 10px', fontSize: '0.86rem' }}
                >
                  {SPEECH_RATE_OPTIONS.map((r) => (
                    <option key={r.value} value={r.value}>
                      {r.label}
                    </option>
                  ))}
                </select>
              </label>

              <button
                type="button"
                className="btn btn-sm"
                style={{
                  background: activeColor.accentSoft,
                  color: activeColor.accent,
                  border: `1px solid ${activeColor.accent}`,
                  justifyContent: 'center',
                }}
                onClick={() => {
                  unlockPlayback();
                  void speak(`Hi! I'm TARS speaking with the ${activeVoice.label} accent.`, true, prefsRef.current.voice, prefsRef.current.speechRate);
                }}
              >
                <Volume2 size={14} /> Preview Voice
              </button>

              <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: '0.84rem', cursor: 'pointer' }}>
                <span>Speak replies when I use voice</span>
                <input type="checkbox" checked={prefs.voiceReply} onChange={(e) => updatePrefs({ voiceReply: e.target.checked })} />
              </label>
              <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: '0.84rem', cursor: 'pointer' }}>
                <span>Auto-send voice notes after pause</span>
                <input type="checkbox" checked={prefs.autoSendVoice} onChange={(e) => updatePrefs({ autoSendVoice: e.target.checked })} />
              </label>
            </div>
          )}

          {/* Personality & Style Sub-panel */}
          {settingsSection === 'personality' && (
            <div style={{ display: 'grid', gap: 12 }}>
              <div style={{ display: 'grid', gap: 6 }}>
                <span style={{ fontSize: '0.78rem', fontWeight: 700, color: activeTheme.muted }}>RESPONSE STYLE</span>
                {STYLE_OPTIONS.map((st) => {
                  const selected = prefs.style === st.value;
                  return (
                    <button
                      key={st.value}
                      type="button"
                      onClick={() => updatePrefs({ style: st.value })}
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        padding: '8px 12px',
                        borderRadius: 10,
                        border: `1.5px solid ${selected ? activeColor.accent : activeTheme.border}`,
                        background: selected ? activeColor.accentSoft : 'transparent',
                        color: activeTheme.text,
                        cursor: 'pointer',
                        textAlign: 'left',
                      }}
                    >
                      <strong style={{ fontSize: '0.84rem' }}>{st.label}</strong>
                      <span style={{ fontSize: '0.76rem', color: activeTheme.muted }}>{st.desc}</span>
                    </button>
                  );
                })}
              </div>

              <div>
                <div style={{ fontSize: '0.78rem', fontWeight: 700, color: activeTheme.muted, marginBottom: 6 }}>
                  HUMOR SETTING ({prefs.humorLevel}%)
                </div>
                <div style={{ display: 'flex', gap: 6 }}>
                  {[0, 50, 75, 100].map((lvl) => (
                    <button
                      key={lvl}
                      type="button"
                      onClick={() => updatePrefs({ humorLevel: lvl })}
                      style={{
                        flex: 1,
                        padding: '6px 0',
                        borderRadius: 8,
                        border: `1.5px solid ${prefs.humorLevel === lvl ? activeColor.accent : activeTheme.border}`,
                        background: prefs.humorLevel === lvl ? activeColor.accentSoft : 'transparent',
                        color: activeTheme.text,
                        fontSize: '0.8rem',
                        cursor: 'pointer',
                      }}
                    >
                      {lvl}%
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* Chat Preferences Sub-panel */}
          {settingsSection === 'preferences' && (
            <div style={{ display: 'grid', gap: 10 }}>
              <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: '0.84rem', cursor: 'pointer' }}>
                <span>Show source citations under replies</span>
                <input type="checkbox" checked={prefs.showSources} onChange={(e) => updatePrefs({ showSources: e.target.checked })} />
              </label>
              <label style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: '0.84rem', cursor: 'pointer' }}>
                <span>Press Enter to send</span>
                <input type="checkbox" checked={prefs.enterToSend} onChange={(e) => updatePrefs({ enterToSend: e.target.checked })} />
              </label>
              <div>
                <div style={{ fontSize: '0.78rem', fontWeight: 700, color: activeTheme.muted, marginBottom: 6 }}>TEXT SIZE</div>
                <div style={{ display: 'flex', gap: 6 }}>
                  {(['small', 'medium', 'large'] as TextSizeOption[]).map((sz) => (
                    <button
                      key={sz}
                      type="button"
                      onClick={() => updatePrefs({ textSize: sz })}
                      style={{
                        flex: 1,
                        padding: '6px 0',
                        borderRadius: 8,
                        border: `1.5px solid ${prefs.textSize === sz ? activeColor.accent : activeTheme.border}`,
                        background: prefs.textSize === sz ? activeColor.accentSoft : 'transparent',
                        color: activeTheme.text,
                        fontSize: '0.8rem',
                        textTransform: 'capitalize',
                        cursor: 'pointer',
                      }}
                    >
                      {sz}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* Custom Instructions Sub-panel */}
          {settingsSection === 'instructions' && (
            <div style={{ display: 'grid', gap: 8 }}>
              <div style={{ fontSize: '0.8rem', color: activeTheme.muted }}>
                Tell TARS how you&apos;d like it to respond (like ChatGPT/Claude custom instructions).
              </div>
              <textarea
                aria-label="Custom instructions"
                rows={3}
                maxLength={400}
                value={prefs.customInstructions}
                onChange={(e) => updatePrefs({ customInstructions: e.target.value })}
                placeholder="e.g., Keep answers short, call me Chief, focus on exam prep..."
                style={{
                  background: activeTheme.botBubbleBg,
                  color: activeTheme.text,
                  border: `1px solid ${activeTheme.border}`,
                  borderRadius: 10,
                  padding: 10,
                  fontSize: '0.85rem',
                  resize: 'vertical',
                }}
              />
              <div style={{ fontSize: '0.72rem', color: activeTheme.muted, textAlign: 'right' }}>
                {prefs.customInstructions.length}/400
              </div>
            </div>
          )}

          {/* Data & Storage Sub-panel */}
          {settingsSection === 'data' && (
            <div style={{ display: 'grid', gap: 10 }}>
              <div style={{ fontSize: '0.82rem', color: activeTheme.muted }}>
                Conversations clear automatically every time you log in or log out to keep storage clean. Your tasks, routine, and timetable always stay saved.
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                <button
                  type="button"
                  className="btn btn-sm"
                  style={{
                    background: 'rgba(239, 68, 68, 0.14)',
                    color: '#f87171',
                    borderColor: 'rgba(239, 68, 68, 0.35)',
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 5,
                  }}
                  onClick={handleClearChat}
                >
                  <Trash2 size={14} />
                  Clear current chat
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  style={{
                    background: 'transparent',
                    color: activeTheme.text,
                    borderColor: activeTheme.border,
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: 5,
                  }}
                  onClick={handleResetSettings}
                >
                  <RotateCcw size={14} />
                  Reset TARS settings
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Avatar & Greeting */}
      <div style={{ textAlign: 'center', padding: '12px 8px 6px' }}>
        <div
          style={{
            width: 66,
            height: 66,
            margin: '0 auto 8px',
            borderRadius: '50%',
            background: activeColor.avatarGrad,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            boxShadow: `0 6px 20px ${activeColor.accentSoft}`,
          }}
        >
          {renderAvatar(66)}
        </div>
        <h2 style={{ margin: 0, fontSize: '1.5rem', color: activeTheme.text }}>
          {firstName ? `Hey ${firstName}, I'm TARS.` : "Hey! I'm TARS."}
        </h2>
        <p style={{ margin: '4px 0 0', fontSize: '0.88rem', color: activeTheme.muted }}>
          Ask about tasks, routine, or tell me to update your timetable — by text or voice!
        </p>
      </div>

      {/* 4 Quick Action Tiles */}
      <div className="chatbot-quick-grid">
        {QUICK_ACTIONS.map((qa) => {
          const Icon = qa.icon;
          return (
            <button
              key={qa.label}
              type="button"
              className="chatbot-quick-tile"
              disabled={sending}
              onClick={() => void sendMessage(qa.label)}
              style={{ background: activeTheme.tileBg, color: activeTheme.text, borderColor: activeTheme.border }}
            >
              <Icon size={18} color={activeColor.accent} style={{ flexShrink: 0 }} />
              <span>{qa.label}</span>
            </button>
          );
        })}
      </div>

      {/* Conversation History (clean, no debug labels) */}
      <div style={{ flex: 1, overflowY: 'auto', display: 'grid', gap: 10, padding: '10px 4px', maxHeight: 360 }}>
        {messages.map((m) => (
          <div
            key={m.id}
            style={{
              justifySelf: m.role === 'user' ? 'end' : 'start',
              display: 'flex',
              alignItems: 'flex-end',
              gap: 8,
              maxWidth: '86%',
            }}
          >
            {m.role === 'assistant' && (
              <div
                style={{
                  width: 28,
                  height: 28,
                  borderRadius: '50%',
                  background: activeColor.avatarGrad,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  flexShrink: 0,
                }}
              >
                {renderAvatar(28)}
              </div>
            )}

            <div
              style={{
                background: m.role === 'user' ? activeColor.userBubble : activeTheme.botBubbleBg,
                border: m.role === 'user' ? 'none' : `1px solid ${activeTheme.border}`,
                color: m.role === 'user' ? '#ffffff' : activeTheme.botBubbleText,
                padding: '10px 14px',
                borderRadius: m.role === 'user' ? '16px 16px 4px 16px' : '16px 16px 16px 4px',
                fontSize: TEXT_SIZE_MAP[prefs.textSize],
                whiteSpace: 'pre-line',
              }}
            >
              <div>{m.content}</div>
              {prefs.showSources && m.role === 'assistant' && m.sources && m.sources.length > 0 && (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginTop: 6 }}>
                  {m.sources.slice(0, 4).map((src) => (
                    <span
                      key={src.id}
                      title={src.snippet}
                      style={{
                        fontSize: '0.64rem',
                        padding: '2px 6px',
                        borderRadius: 999,
                        background: activeColor.accentSoft,
                        border: `1px solid ${activeColor.accent}`,
                        color: activeTheme.botBubbleText,
                      }}
                    >
                      {src.title}
                    </span>
                  ))}
                </div>
              )}
              {m.role === 'assistant' && (
                <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 4 }}>
                  <button
                    type="button"
                    onClick={() => {
                      unlockPlayback();
                      void speak(m.content, true);
                    }}
                    aria-label="Read message aloud"
                    title="Listen"
                    style={{ background: 'transparent', border: 'none', color: activeColor.accent, cursor: 'pointer', padding: 0, display: 'inline-flex', alignItems: 'center' }}
                  >
                    <Volume2 size={14} />
                  </button>
                </div>
              )}
            </div>
          </div>
        ))}
        {sending && (
          <div
            style={{
              justifySelf: 'start',
              background: activeTheme.botBubbleBg,
              border: `1px solid ${activeTheme.border}`,
              color: activeTheme.muted,
              padding: '8px 14px',
              borderRadius: 14,
              fontSize: '0.85rem',
            }}
          >
            TARS is thinking...
          </div>
        )}
        <div ref={endRef} />
      </div>

      {/* Confirmation Card */}
      {pendingConfirm && (
        <div style={{ background: activeTheme.panelBg, border: `1px solid ${activeColor.accent}`, borderRadius: 12, padding: 12, marginBottom: 10 }}>
          <div style={{ fontWeight: 700, color: activeColor.accent, marginBottom: 4 }}>{pendingConfirm.title}</div>
          <div style={{ fontSize: '0.86rem', marginBottom: 10, color: activeTheme.text }}>{pendingConfirm.summary}</div>
          <div style={{ display: 'flex', gap: 8 }}>
            <button
              type="button"
              className="btn btn-success btn-sm"
              disabled={sending}
              onClick={() => {
                const payload = pendingConfirm;
                setPendingConfirm(null);
                void sendMessage('Yes, confirm', payload);
              }}
            >
              Confirm &amp; Apply
            </button>
            <button
              type="button"
              className="btn btn-outline btn-sm"
              style={{ color: activeTheme.text, borderColor: activeTheme.border }}
              onClick={() => setPendingConfirm(null)}
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {proposal && proposal.status === 'pending' && (
        <div style={{ marginBottom: 10, color: 'var(--text-primary)' }}>
          <ProposalBanner proposal={proposal} isOnline={isOnline} onApprove={handleApproveProposal} onReject={handleRejectProposal} />
        </div>
      )}

      {micNote && <div style={{ fontSize: '0.8rem', color: activeColor.accent, marginBottom: 6 }}>{micNote}</div>}
      {error && <div style={{ fontSize: '0.82rem', color: '#fca5a5', marginBottom: 6 }}>{error}</div>}

      {/* Composer Bar */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void sendMessage(input);
        }}
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 8,
          width: '100%',
          maxWidth: '100%',
          boxSizing: 'border-box',
          overflow: 'hidden',
          background: activeTheme.panelBg,
          border: `1px solid ${activeTheme.border}`,
          borderRadius: 14,
          padding: '6px 8px',
          marginTop: 8,
        }}
      >
        <button
          type="button"
          className="btn btn-sm"
          disabled={transcribing}
          style={{
            flexShrink: 0,
            width: 38,
            height: 38,
            padding: 0,
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            background: listening ? '#dc2626' : transcribing ? '#f59e0b' : activeColor.accentSoft,
            color: listening || transcribing ? '#ffffff' : activeColor.accent,
            borderRadius: 10,
            borderColor: 'transparent',
          }}
          onClick={handleVoiceInput}
          aria-label="Voice input"
          title={listening ? 'Stop and send' : transcribing ? 'Transcribing...' : 'Talk to TARS'}
        >
          {listening ? <MicOff size={18} /> : <Mic size={18} />}
        </button>

        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !prefs.enterToSend && !e.ctrlKey && !e.metaKey) {
              e.preventDefault();
            }
          }}
          placeholder="Talk or type to TARS..."
          style={{
            flex: 1,
            minWidth: 0,
            width: '100%',
            background: 'transparent',
            border: 'none',
            color: activeTheme.text,
            fontSize: '0.94rem',
            outline: 'none',
            padding: '6px 4px',
          }}
        />

        <button
          type="submit"
          className="btn btn-sm"
          disabled={sending || !input.trim()}
          style={{
            flexShrink: 0,
            width: 38,
            height: 38,
            padding: 0,
            display: 'inline-flex',
            alignItems: 'center',
            justifyContent: 'center',
            background: activeColor.userBubble,
            color: '#ffffff',
            borderRadius: 10,
            border: 'none',
          }}
          aria-label="Send message"
        >
          <Send size={16} />
        </button>
      </form>
    </div>
  );
};
