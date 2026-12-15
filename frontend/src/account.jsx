import { ArrowRight, DoorOpen, Languages, LogOut, Shield } from 'lucide-react';
import { useState } from 'react';
import { languages } from './copy';
import { ErrorMessage, Field, LoadState, PageHeader, useAction } from './ui';

export function Login({ api, t, login, sessionError }) {
  const [registering, setRegistering] = useState(false);
  return <div className="login-page">
    <div className="login-photo" aria-hidden="true" />
    <div className="login-card surface">
      <span className="brand-mark"><DoorOpen size={23} /></span>
      <AuthForm
        key={registering ? 'register' : 'login'}
        api={api}
        t={t}
        login={login}
        sessionError={sessionError}
        registering={registering}
        toggle={() => setRegistering(!registering)}
      />
    </div>
  </div>;
}

function AuthForm({ api, t, login, sessionError, registering, toggle }) {
  const action = useAction();
  const label = registering ? 'register' : 'signIn';
  return <>
    <h1>{t(label)}</h1>
    <p className="subtle">{t(registering ? 'registerStudent' : 'useAccount')}</p>
    <form onSubmit={event => {
      event.preventDefault();
      const data = Object.fromEntries(new FormData(event.currentTarget));
      action.run(async () => {
        await api.request(registering ? 'auth/register/' : 'auth/login/', 'POST', data);
        login(await api.request('users/me/'));
      });
    }}>
      {registering && <Field label={t('fullName')}><input name="full_name" autoComplete="name" maxLength="150" required /></Field>}
      <Field label={t('email')}><input name="email" type="email" autoComplete="username" maxLength="150" required /></Field>
      <Field label={t('password')}>
        <input
          name="password"
          type="password"
          autoComplete={registering ? 'new-password' : 'current-password'}
          minLength={registering ? 8 : undefined}
          maxLength={registering ? 254 : undefined}
          required
        />
      </Field>
      {registering && <Field label={t('confirmPassword')}>
        <input name="password_confirmation" type="password" autoComplete="new-password" minLength="8" maxLength="254" required />
      </Field>}
      <ErrorMessage error={action.error || sessionError} t={t} />
      <button type="submit" className="button primary" disabled={action.busy}>
        {t(action.busy ? 'loading' : label)}<ArrowRight size={17} />
      </button>
      <button type="button" className="button secondary" disabled={action.busy} onClick={toggle}>
        {t(registering ? 'signIn' : 'register')}
      </button>
    </form>
  </>;
}

export function LanguageSelect({ language, change, t, disabled }) {
  return <Field label={t('language')}>
    <select value={language} onChange={event => change(event.target.value)} disabled={disabled}>
      {languages.map(([code, label]) => <option value={code} key={code}>{label}</option>)}
    </select>
  </Field>;
}

export function Account({ api, t, user, language, setLanguage, theme, setTheme, setUser, canManage, access, retryAccess, signOut, changed }) {
  const profile = useAction();
  const password = useAction();
  const preferences = useAction();
  const session = useAction();
  const initials = user.full_name.split(/\s+/).filter(Boolean).slice(0, 2).map(name => name[0]).join('');

  return <>
    <PageHeader title={t('account')}>
      <button type="button" className="button secondary" disabled={session.busy} onClick={() => session.run(async () => {
        await api.request('auth/logout/', 'POST');
        signOut();
      })}><LogOut size={17} />{t('signOut')}</button>
    </PageHeader>
    <ErrorMessage error={session.error} t={t} />

    <div className="account-grid">
      <section className="surface account-card">
        <div className="account-id"><span className="avatar large">{initials}</span><div><h2>{user.full_name}</h2><p className="subtle">{t(user.role)} · {user.email}</p></div></div>
        <h3>{t('profile')}</h3>
        <form key={user.id} onSubmit={event => {
          event.preventDefault();
          const data = Object.fromEntries(new FormData(event.currentTarget));
          profile.run(async () => {
            setUser(await api.request('users/' + user.id + '/', 'PATCH', data));
            changed('saved');
          });
        }}>
          <Field label={t('fullName')}><input name="full_name" defaultValue={user.full_name} required maxLength="150" /></Field>
          <div className="form-grid">
            <Field label={t('phone')}><input name="phone" type="tel" defaultValue={user.phone} /></Field>
            <Field label={t('identity')}><input name="identity_number" defaultValue={user.identity_number} /></Field>
          </div>
          <ErrorMessage error={profile.error} t={t} />
          <div className="form-actions"><button type="submit" className="button primary" disabled={profile.busy}>{t('save')}</button></div>
        </form>
        <hr />
        <h3>{t('changePassword')}</h3>
        <form onSubmit={event => {
          event.preventDefault();
          const form = event.currentTarget;
          const data = Object.fromEntries(new FormData(form));
          password.run(async () => {
            await api.request('users/me/change-password/', 'POST', data);
            form.reset();
            changed('passwordChanged');
            signOut();
          });
        }}>
          <div className="form-grid">
            <Field label={t('currentPassword')}><input name="current_password" type="password" autoComplete="current-password" required /></Field>
            <Field label={t('newPassword')}><input name="new_password" type="password" autoComplete="new-password" minLength="8" required /></Field>
          </div>
          <ErrorMessage error={password.error} t={t} />
          <div className="form-actions"><button type="submit" className="button secondary" disabled={password.busy}>{t('changePassword')}</button></div>
        </form>
      </section>
      <div className="account-side">
        <section className="surface account-card">
          <h2><Languages size={20} />{t('language')}</h2>
          <LanguageSelect language={language} t={t} disabled={preferences.busy} change={code => preferences.run(async () => {
            setUser(await api.request('users/me/language/', 'PATCH', { preferred_language: code }));
            setLanguage(code);
          })} />
          <ErrorMessage error={preferences.error} t={t} />
          <Field label={t('theme')}><select value={theme} onChange={event => setTheme(event.target.value)}>
            <option value="light">{t('light')}</option><option value="dark">{t('dark')}</option>
          </select></Field>
        </section>
        {access.error && <LoadState result={access} t={t} retry={retryAccess} />}
        {canManage &&
          <a className="button secondary management-link" href="#manage"><Shield size={17} />{t('manage')}<ArrowRight size={16} /></a>}
      </div>
    </div>
  </>;
}
