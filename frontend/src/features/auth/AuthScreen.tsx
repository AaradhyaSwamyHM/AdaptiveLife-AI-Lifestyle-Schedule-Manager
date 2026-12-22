import React, { useEffect, useState } from 'react';
import { ArrowLeft, CalendarClock, KeyRound, Lock, Mail, RotateCcw, ShieldCheck, User } from 'lucide-react';
import { useAuth } from '../../app/AuthContext';
import {
  firebaseRegister,
  firebaseResetPassword,
  firebaseSignIn,
  firebaseSignInWithGoogle,
  isFirebaseConfigured,
} from '../../firebase/firebase';
import { api } from '../../services/api';

function formatFirebaseError(err: unknown): string {
  const raw = err instanceof Error ? err.message : 'Authentication failed.';
  if (raw.includes('auth/invalid-credential') || raw.includes('auth/wrong-password')) {
    return 'Invalid email or password.';
  }
  if (raw.includes('auth/user-not-found')) {
    return 'No account found with that email address.';
  }
  if (raw.includes('auth/email-already-in-use')) {
    return 'An account with this email already exists.';
  }
  if (raw.includes('auth/weak-password')) {
    return 'Password should be at least 6 characters.';
  }
  if (raw.includes('auth/popup-closed-by-user')) {
    return 'Google sign-in popup was closed before completing.';
  }
  return raw;
}

function formatCountdown(seconds: number): string {
  const s = Math.max(0, seconds);
  const mm = String(Math.floor(s / 60)).padStart(2, '0');
  const ss = String(s % 60).padStart(2, '0');
  return `${mm}:${ss}`;
}

export const AuthScreen: React.FC = () => {
  const { setSession, authNotice, clearAuthNotice } = useAuth();
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [forgotStep, setForgotStep] = useState<'none' | 'email' | 'otp' | 'register_otp'>('none');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [otp, setOtp] = useState('');
  const [resendSeconds, setResendSeconds] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  useEffect(() => {
    if (resendSeconds <= 0) return;
    const timer = window.setInterval(() => {
      setResendSeconds((prev) => (prev <= 1 ? 0 : prev - 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [resendSeconds]);

  const finalizeFirebaseLogin = async (token: string, uid: string, displayName?: string | null) => {
    localStorage.setItem('al_access_token', token);
    localStorage.setItem('al_user_id', uid);
    let prof = await api.getMe();
    if (displayName && !prof.full_name) {
      prof = await api.updateMe({ full_name: displayName });
    }
    setSession(token, uid, prof);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfo(null);
    clearAuthNotice();
    setLoading(true);
    try {
      if (isFirebaseConfigured) {
        if (mode === 'login') {
          const { token, user } = await firebaseSignIn(email, password);
          await finalizeFirebaseLogin(token, user.uid, user.displayName);
        } else {
          const { token, user } = await firebaseRegister(email, password, fullName);
          await finalizeFirebaseLogin(token, user.uid, fullName.trim() || user.displayName);
        }
      } else {
        if (mode === 'login') {
          const res = await api.login({ email: email.trim(), password });
          setSession(res.access_token, res.user.id, res.profile);
        } else {
          // Enforce real email verification via 6-digit OTP before creating an account
          const res = await api.requestRegisterOtp({ email: email.trim(), password, full_name: fullName.trim() });
          setInfo(res.message);
          setResendSeconds(res.resend_after_seconds || 120);
          setOtp('');
          setForgotStep('register_otp');
        }
      }
    } catch (err) {
      setError(
        isFirebaseConfigured ? formatFirebaseError(err) : err instanceof Error ? err.message : 'Authentication failed.'
      );
    } finally {
      setLoading(false);
    }
  };

  const handleSendOtp = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!email.trim()) {
      setError('Please enter your Gmail / email address.');
      return;
    }
    setError(null);
    setInfo(null);
    clearAuthNotice();
    setLoading(true);
    try {
      if (isFirebaseConfigured) {
        await firebaseResetPassword(email);
        setInfo(`A sign-in reset link was sent to ${email.trim()} via Firebase.`);
        setResendSeconds(120);
        setForgotStep('email');
      } else {
        const res = await api.requestOtp(email.trim());
        setInfo(res.message);
        setResendSeconds(res.resend_after_seconds || 120);
        setOtp('');
        setForgotStep('otp');
      }
    } catch (err) {
      const msg = isFirebaseConfigured
        ? formatFirebaseError(err)
        : err instanceof Error
          ? err.message
          : 'Could not send OTP.';
      const waitMatch = msg.match(/wait\s+(\d+)\s+seconds/i);
      if (waitMatch) {
        setResendSeconds(Number(waitMatch[1]));
        setForgotStep('otp');
      }
      setError(msg);
    } finally {
      setLoading(false);
    }
  };

  const handleVerifyOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setInfo(null);
    setLoading(true);
    try {
      if (forgotStep === 'register_otp') {
        const res = await api.verifyRegisterOtp({
          email: email.trim(),
          otp: otp.trim(),
          password,
          full_name: fullName.trim(),
        });
        setSession(res.access_token, res.user.id, res.profile);
      } else {
        const res = await api.verifyOtp({ email: email.trim(), otp: otp.trim() });
        setSession(res.access_token, res.user.id, res.profile);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Invalid OTP code.');
    } finally {
      setLoading(false);
    }
  };

  const handleResendRegisterOtp = async () => {
    setError(null);
    setInfo(null);
    setLoading(true);
    try {
      const res = await api.requestRegisterOtp({
        email: email.trim(),
        password,
        full_name: fullName.trim(),
      });
      setInfo(res.message);
      setResendSeconds(res.resend_after_seconds || 120);
      setOtp('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not resend verification code.');
    } finally {
      setLoading(false);
    }
  };

  const handleGoogleSignIn = async () => {
    setError(null);
    setInfo(null);
    clearAuthNotice();
    setLoading(true);
    try {
      const { token, user } = await firebaseSignInWithGoogle();
      await finalizeFirebaseLogin(token, user.uid, user.displayName);
    } catch (err) {
      setError(formatFirebaseError(err));
    } finally {
      setLoading(false);
    }
  };

  const resetToSignIn = () => {
    setForgotStep('none');
    setError(null);
    setInfo(null);
    setOtp('');
  };

  return (
    <div
      style={{
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 20,
        background: 'var(--bg-page)',
      }}
    >
      <div className="card" style={{ maxWidth: 440, width: '100%', padding: 28 }}>
        <div style={{ textAlign: 'center', marginBottom: 20 }}>
          <div
            style={{
              width: 56,
              height: 56,
              borderRadius: 16,
              background: 'linear-gradient(135deg, var(--accent-strong), var(--accent))',
              color: 'var(--accent-contrast)',
              display: 'inline-flex',
              alignItems: 'center',
              justifyContent: 'center',
              marginBottom: 10,
            }}
          >
            <CalendarClock size={28} />
          </div>
          <h1 style={{ margin: 0, fontSize: '1.35rem', color: 'var(--text-primary)' }}>
            Adaptive Lifestyle & Schedule Manager
          </h1>
          <p style={{ margin: '6px 0 0', fontSize: '0.86rem', color: 'var(--text-secondary)' }}>
            AI-powered adaptive timetable, TARS assistant &amp; wellbeing tracker
          </p>
        </div>

        {authNotice && (
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 8,
              padding: 10,
              borderRadius: 10,
              background: 'var(--warning-bg)',
              color: 'var(--warning)',
              fontSize: '0.83rem',
              marginBottom: 14,
            }}
          >
            <Lock size={15} style={{ flexShrink: 0 }} />
            <span>{authNotice}</span>
          </div>
        )}

        {forgotStep === 'none' ? (
          <>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 8, marginBottom: 18 }}>
              <button
                type="button"
                className={`btn btn-sm ${mode === 'login' ? 'btn-primary' : 'btn-outline'}`}
                onClick={() => {
                  setMode('login');
                  setError(null);
                  setInfo(null);
                }}
              >
                Sign In
              </button>
              <button
                type="button"
                className={`btn btn-sm ${mode === 'register' ? 'btn-primary' : 'btn-outline'}`}
                onClick={() => {
                  setMode('register');
                  setError(null);
                  setInfo(null);
                }}
              >
                Register
              </button>
            </div>

            <form onSubmit={handleSubmit} style={{ display: 'grid', gap: 14 }}>
              {mode === 'register' && (
                <div>
                  <label className="field-label" htmlFor="auth-name">
                    Full Name
                  </label>
                  <div style={{ position: 'relative' }}>
                    <User size={16} style={{ position: 'absolute', left: 12, top: 12, color: 'var(--text-muted)' }} />
                    <input
                      id="auth-name"
                      className="input"
                      style={{ paddingLeft: 36 }}
                      placeholder="e.g. Aaradhya Swamy"
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      required
                    />
                  </div>
                </div>
              )}

              <div>
                <label className="field-label" htmlFor="auth-email">
                  Email Address
                </label>
                <div style={{ position: 'relative' }}>
                  <Mail size={16} style={{ position: 'absolute', left: 12, top: 12, color: 'var(--text-muted)' }} />
                  <input
                    id="auth-email"
                    type="email"
                    className="input"
                    style={{ paddingLeft: 36 }}
                    placeholder="you@gmail.com"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    required
                  />
                </div>
              </div>

              <div>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <label className="field-label" htmlFor="auth-password" style={{ marginBottom: 4 }}>
                    Password
                  </label>
                  {mode === 'login' && (
                    <button
                      type="button"
                      onClick={() => {
                        setError(null);
                        setInfo(null);
                        setForgotStep('email');
                      }}
                      style={{
                        background: 'none',
                        border: 'none',
                        padding: 0,
                        color: 'var(--accent)',
                        fontSize: '0.8rem',
                        fontWeight: 600,
                        cursor: 'pointer',
                        marginBottom: 4,
                      }}
                    >
                      Forgot password?
                    </button>
                  )}
                </div>
                <div style={{ position: 'relative' }}>
                  <KeyRound size={16} style={{ position: 'absolute', left: 12, top: 12, color: 'var(--text-muted)' }} />
                  <input
                    id="auth-password"
                    type="password"
                    className="input"
                    style={{ paddingLeft: 36 }}
                    placeholder="Minimum 6 characters"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    minLength={6}
                    required
                  />
                </div>
              </div>

              {error && (
                <div style={{ padding: 10, borderRadius: 8, background: 'var(--danger-bg)', color: 'var(--danger)', fontSize: '0.84rem' }}>
                  {error}
                </div>
              )}
              {info && (
                <div style={{ padding: 10, borderRadius: 8, background: 'var(--success-bg)', color: 'var(--success)', fontSize: '0.84rem' }}>
                  {info}
                </div>
              )}

              <button type="submit" className="btn btn-primary" disabled={loading} style={{ width: '100%' }}>
                {loading ? 'Please wait...' : mode === 'login' ? 'Sign In' : 'Send Verification OTP'}
              </button>
              {mode === 'register' && (
                <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', textAlign: 'center' }}>
                  Only real, verified email addresses can register — we&apos;ll send a 6-digit OTP to confirm your inbox.
                </div>
              )}

              {isFirebaseConfigured && (
                <button
                  type="button"
                  className="btn btn-outline"
                  disabled={loading}
                  onClick={handleGoogleSignIn}
                  style={{ width: '100%' }}
                >
                  Continue with Google
                </button>
              )}
            </form>
          </>
        ) : forgotStep === 'email' ? (
          <form onSubmit={handleSendOtp} style={{ display: 'grid', gap: 14 }}>
            <button
              type="button"
              onClick={resetToSignIn}
              style={{
                justifySelf: 'start',
                display: 'inline-flex',
                alignItems: 'center',
                gap: 5,
                background: 'none',
                border: 'none',
                padding: 0,
                color: 'var(--accent)',
                fontSize: '0.82rem',
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              <ArrowLeft size={14} /> Back to Sign In
            </button>

            <div>
              <h2 style={{ margin: 0, fontSize: '1.08rem', color: 'var(--text-primary)' }}>Sign in with Gmail OTP</h2>
              <p style={{ margin: '4px 0 0', fontSize: '0.83rem', color: 'var(--text-secondary)' }}>
                Enter your registered Gmail address. We&apos;ll send a 6-digit OTP so you can verify and sign straight in.
              </p>
            </div>

            <div>
              <label className="field-label" htmlFor="otp-email">
                Gmail / Email Address
              </label>
              <div style={{ position: 'relative' }}>
                <Mail size={16} style={{ position: 'absolute', left: 12, top: 12, color: 'var(--text-muted)' }} />
                <input
                  id="otp-email"
                  type="email"
                  className="input"
                  style={{ paddingLeft: 36 }}
                  placeholder="yourname@gmail.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                />
              </div>
            </div>

            {error && (
              <div style={{ padding: 10, borderRadius: 8, background: 'var(--danger-bg)', color: 'var(--danger)', fontSize: '0.84rem' }}>
                {error}
              </div>
            )}
            {info && (
              <div style={{ padding: 10, borderRadius: 8, background: 'var(--success-bg)', color: 'var(--success)', fontSize: '0.84rem' }}>
                {info}
              </div>
            )}

            <button type="submit" className="btn btn-primary" disabled={loading || resendSeconds > 0} style={{ width: '100%' }}>
              {loading
                ? 'Sending OTP...'
                : resendSeconds > 0
                  ? `Resend in ${formatCountdown(resendSeconds)}`
                  : 'Send OTP'}
            </button>
          </form>
        ) : (
          <form onSubmit={handleVerifyOtp} style={{ display: 'grid', gap: 14 }}>
            <button
              type="button"
              onClick={resetToSignIn}
              style={{
                justifySelf: 'start',
                display: 'inline-flex',
                alignItems: 'center',
                gap: 5,
                background: 'none',
                border: 'none',
                padding: 0,
                color: 'var(--accent)',
                fontSize: '0.82rem',
                fontWeight: 600,
                cursor: 'pointer',
              }}
            >
              <ArrowLeft size={14} /> Back to Sign In
            </button>

            <div>
              <h2 style={{ margin: 0, fontSize: '1.08rem', color: 'var(--text-primary)' }}>
                {forgotStep === 'register_otp' ? 'Verify Your Email' : 'Verify OTP'}
              </h2>
              <p style={{ margin: '4px 0 0', fontSize: '0.83rem', color: 'var(--text-secondary)' }}>
                {forgotStep === 'register_otp'
                  ? 'Enter the 6-digit code sent to '
                  : 'Enter the 6-digit code sent to '}
                <strong>{email}</strong>
                {forgotStep === 'register_otp' ? ' to create your account.' : '.'}
              </p>
            </div>

            <div>
              <label className="field-label" htmlFor="otp-code">
                6-Digit OTP Code
              </label>
              <input
                id="otp-code"
                type="text"
                inputMode="numeric"
                maxLength={6}
                className="input"
                placeholder="123456"
                value={otp}
                onChange={(e) => setOtp(e.target.value.replace(/\D/g, '').slice(0, 6))}
                style={{ letterSpacing: '0.35em', textAlign: 'center', fontSize: '1.25rem', fontWeight: 700 }}
                required
              />
            </div>

            {error && (
              <div style={{ padding: 10, borderRadius: 8, background: 'var(--danger-bg)', color: 'var(--danger)', fontSize: '0.84rem' }}>
                {error}
              </div>
            )}
            {info && (
              <div style={{ padding: 10, borderRadius: 8, background: 'var(--success-bg)', color: 'var(--success)', fontSize: '0.84rem' }}>
                {info}
              </div>
            )}

            <button type="submit" className="btn btn-primary" disabled={loading || otp.length !== 6} style={{ width: '100%' }}>
              {loading ? 'Verifying...' : forgotStep === 'register_otp' ? 'Verify & Create Account' : 'Verify & Sign In'}
            </button>

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.81rem', color: 'var(--text-secondary)' }}>
              <span>Didn&apos;t receive the code?</span>
              <button
                type="button"
                className="btn btn-outline btn-sm"
                disabled={loading || resendSeconds > 0}
                onClick={() => void (forgotStep === 'register_otp' ? handleResendRegisterOtp() : handleSendOtp())}
              >
                <RotateCcw size={13} />
                {resendSeconds > 0 ? `Resend in ${formatCountdown(resendSeconds)}` : 'Resend OTP'}
              </button>
            </div>
          </form>
        )}

        <div style={{ marginTop: 16, display: 'flex', alignItems: 'center', gap: 6, fontSize: '0.76rem', color: 'var(--text-muted)', justifyContent: 'center', textAlign: 'center' }}>
          <ShieldCheck size={14} style={{ flexShrink: 0 }} />
          <span>
            {isFirebaseConfigured
              ? 'Protected by Firebase Auth • Auto-locks on device screen lock'
              : 'Local auth active • Add Firebase / Gmail SMTP keys in .env when ready'}
          </span>
        </div>
      </div>
    </div>
  );
};
