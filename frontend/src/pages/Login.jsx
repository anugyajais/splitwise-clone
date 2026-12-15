import { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import styles from './Login.module.css';
import { login, signup } from '../utils/api';

// Only same-site paths, so a crafted ?next= can't send someone to another site.
// Browsers treat a leading '/\' like '//', so both are refused.
const safeNext = (next) => (next && /^\/(?![/\\])/.test(next) ? next : '/');

export default function Login({ mode = 'login' }) {
  const isSignup = mode === 'signup';
  const [form, setForm] = useState({ username: '', password: '', email: '', display_name: '' });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = safeNext(params.get('next'));
  const update = (field) => (e) => setForm({ ...form, [field]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      if (isSignup) {
        await signup(form);
      } else {
        await login(form.username, form.password);
      }
      navigate(next, { replace: true });
    } catch (err) {
      setError(err.status === 401 ? 'Wrong username, email or password.' : err.message);
    } finally {
      setBusy(false);
    }
  };

  const otherLink = `${isSignup ? '/login' : '/signup'}${params.get('next') ? `?next=${encodeURIComponent(next)}` : ''}`;

  return (
    <div className={styles.wrapper}>
      <main className={styles.authCard}>
        <h1 className={styles.logo}>Shared expenses</h1>
        <p className={styles.subtitle}>
          {isSignup ? 'Create an account to start splitting.' : 'Log in to see your groups.'}
        </p>

        {error && (
          <div className={styles.errorText} role="alert">
            {error}
          </div>
        )}

        <form onSubmit={submit}>
          <div className={styles.formGroup}>
            <label className={styles.label} htmlFor="username">
              {isSignup ? 'Username' : 'Username or email'}
            </label>
            <input
              id="username"
              className={styles.input}
              value={form.username}
              onChange={update('username')}
              autoComplete="username"
              required
            />
          </div>
          {isSignup && (
            <>
              <div className={styles.formGroup}>
                <label className={styles.label} htmlFor="display_name">
                  Your name
                </label>
                <input
                  id="display_name"
                  className={styles.input}
                  value={form.display_name}
                  onChange={update('display_name')}
                  autoComplete="name"
                  placeholder="How others see you"
                />
              </div>
              <div className={styles.formGroup}>
                <label className={styles.label} htmlFor="email">
                  Email (optional)
                </label>
                <input
                  id="email"
                  type="email"
                  className={styles.input}
                  value={form.email}
                  onChange={update('email')}
                  autoComplete="email"
                />
              </div>
            </>
          )}
          <div className={styles.formGroup}>
            <label className={styles.label} htmlFor="password">
              Password
            </label>
            <input
              id="password"
              type="password"
              className={styles.input}
              value={form.password}
              onChange={update('password')}
              autoComplete={isSignup ? 'new-password' : 'current-password'}
              required
            />
          </div>
          <button type="submit" className={styles.loginBtn} disabled={busy}>
            {busy ? 'Please wait…' : isSignup ? 'Create account' : 'Log in'}
          </button>
        </form>

        <p className={styles.switch}>
          {isSignup ? 'Already have an account? ' : 'New here? '}
          <Link to={otherLink}>{isSignup ? 'Log in' : 'Create an account'}</Link>
        </p>
      </main>
    </div>
  );
}
