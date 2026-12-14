import { useEffect, useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Bell, DoorOpen, Moon, Sun } from 'lucide-react';
import { Account, LanguageSelect, Login } from './account';
import { createApi } from './api';
import { Bookings } from './bookings';
import { addCampusPhoto } from './campus';
import { languages, words } from './copy';
import Explore from './Explore';
import Inbox from './inbox';
import Manage, { managementTabs } from './manage';
import Schedule from './schedule';
import { Empty, LoadState, useQuery } from './ui';
import './styles.css';

const mainPages = ['explore', 'bookings', 'schedule'];
const pages = [...mainPages, 'inbox', 'account', 'manage'];

function readRoute() {
  const [candidate, query = ''] = location.hash.slice(1).split('?');
  return {
    page: pages.includes(candidate) ? candidate : 'explore',
    room: Number(new URLSearchParams(query).get('room')) || '',
  };
}

function readPreference(key, fallback, choices) {
  const old = localStorage.getItem('roomly-' + key);
  return choices.includes(old) ? old : fallback;
}

async function loadCatalog(api) {
  const [rooms, buildings, types, equipment] = await Promise.all([
    api.request('spaces/catalog/'), api.list('buildings/'),
    api.list('space-types/'), api.list('equipment/'),
  ]);
  return { rooms: rooms.map(addCampusPhoto), buildings, types, equipment };
}

function App() {
  const [language, setLanguage] = useState(() => readPreference('language', 'en', languages.map(([code]) => code)));
  const [theme, setTheme] = useState(() => readPreference('theme', 'light', ['light', 'dark']));
  const [route, setRoute] = useState(readRoute);
  const [session, setSession] = useState({ loading: true, user: null, error: null });
  const [revision, setRevision] = useState(0);
  const [accessRevision, setAccessRevision] = useState(0);
  const [toast, setToast] = useState(null);
  const api = useMemo(() => createApi(language), [language]);
  const t = words(language);
  const { user } = session;

  useEffect(() => {
    const handle = () => { setRoute(readRoute()); window.scrollTo(0, 0); };
    window.addEventListener('hashchange', handle);
    return () => window.removeEventListener('hashchange', handle);
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem('roomly-theme', theme);
  }, [theme]);
  useEffect(() => {
    document.documentElement.lang = language;
    localStorage.setItem('roomly-language', language);
  }, [language]);
  useEffect(() => {
    let current = true;
    api.request('users/me/').then(
      account => { if (current) updateUser(account); },
      error => { if (current) setSession({ loading: false, user: null, error: [401, 403].includes(error.status) ? null : error }); },
    );
    return () => { current = false; };
  }, []);
  useEffect(() => {
    if (!toast) return undefined;
    const timer = setTimeout(() => setToast(null), 4500);
    return () => clearTimeout(timer);
  }, [toast]);

  const catalog = useQuery(() => user ? loadCatalog(api) : null, [api, user?.id, revision]);
  const unread = useQuery(async () => user ? (await api.request('notifications/unread-count/')).count : 0, [api, user?.id, revision], user ? 10000 : undefined);
  const access = useQuery(async () => user ? {
    ...await api.request('users/me/capabilities/'),
    userId: user.id,
  } : null, [api, user?.id, accessRevision]);
  const rights = access.data?.userId === user?.id ? access.data : null;
  const can = permission => Boolean(rights && (rights.administrator || rights.permissions.includes(permission)));
  const tabs = managementTabs(can, Boolean(rights?.administrator));

  function updateUser(account) {
    setSession({ loading: false, user: account, error: null });
    if (languages.some(([code]) => code === account.preferred_language)) setLanguage(account.preferred_language);
  }

  function changed(message) {
    setRevision(value => value + 1);
    if (typeof message === 'string') setToast({ message });
  }

  function retryAccess() {
    setAccessRevision(value => value + 1);
  }

  function afterSignOut() {
    setSession({ loading: false, user: null, error: null });
    location.hash = 'explore';
  }

  const initials = user?.full_name.split(/\s+/).filter(Boolean).slice(0, 2).map(name => name[0]).join('') || '';
  const pageProps = { api, t, language, user, revision, changed, can, emailEnabled: rights?.email_enabled === true };
  const rooms = catalog.data?.rooms || [];

  return <>
    <a className="skip-link" href="#main-content" onClick={event => {
      event.preventDefault();
      document.getElementById('main-content')?.focus();
    }}>{t('skip')}</a>
    <header className="site-header">
      <div className="shell header-inner">
        <a className="brand" href="#explore" aria-label="Roomly"><span className="brand-mark"><DoorOpen size={22} strokeWidth={2.5} /></span><span>roomly<span className="brand-period">.</span></span></a>

        {user && <nav className="main-nav glass" aria-label="Roomly">
          {mainPages.map(page => <a key={page} href={'#' + page} aria-current={route.page === page ? 'page' : undefined}>{t(page)}</a>)}
        </nav>}
        <div className="header-actions">
          {user ? <>
            <button className="icon-button theme-button" type="button" aria-label={t(theme === 'dark' ? 'light' : 'dark')} onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>
              {theme === 'dark' ? <Sun size={19} /> : <Moon size={19} />}
            </button>
            <a className="icon-button bell-button glass" href="#inbox" aria-label={t('inbox') + (unread.data ? ' · ' + unread.data : '')} aria-current={route.page === 'inbox' ? 'page' : undefined}>
              <Bell size={21} />{unread.data > 0 && <span className="bell-dot" />}
            </a>
            <a className="avatar" href="#account" aria-label={t('account')} aria-current={route.page === 'account' ? 'page' : undefined}>{initials}</a>
          </> : <LanguageSelect language={language} change={setLanguage} t={t} />}
        </div>
      </div>
    </header>

    <main id="main-content" className="shell wrap main" tabIndex={-1}>
      {session.loading ? <p className="message" role="status">{t('loading')}</p> :
        !user ? <Login api={api} t={t} login={updateUser} sessionError={session.error} /> :
        <div className="page" key={route.page}>
          {route.page === 'explore' && <Explore
            {...pageProps} catalog={catalog} refresh={changed}
            onBooked={message => { changed(message); location.hash = 'bookings'; }}
            goSchedule={room => { location.hash = 'schedule?room=' + room; }}
          />}
          {route.page === 'bookings' && <Bookings {...pageProps} rooms={rooms} />}
          {route.page === 'schedule' && <Schedule key={route.room || 'rooms'} {...pageProps} rooms={rooms} defaultRoom={route.room} />}
          {route.page === 'inbox' && <Inbox {...pageProps} />}
          {route.page === 'account' && <Account
            {...pageProps} theme={theme} setTheme={setTheme} setLanguage={setLanguage}
            setUser={updateUser} canManage={tabs.length > 0} access={access} retryAccess={retryAccess} signOut={afterSignOut}
          />}
          {route.page === 'manage' && (access.loading || access.error
            ? <LoadState result={access} t={t} retry={retryAccess} />
            : tabs.length
              ? <Manage {...pageProps} administrator={rights.administrator} tabs={tabs} catalog={catalog.data} />
              : <Empty>{t('denied')}</Empty>)}
        </div>}
    </main>
    <footer className="shell site-footer">
      <span>Roomly</span>
      <a className="photo-credit" href="/photo-credits.html">{t('photoCredits')}</a>
    </footer>
    {toast && <div className="toast glass" role="status">{t(toast.message)}</div>}
  </>;
}

const root = createRoot(document.getElementById('root'));
root.render(<App />);
if (import.meta.hot) import.meta.hot.dispose(() => root.unmount());
