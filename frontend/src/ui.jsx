import { cloneElement, useEffect, useId, useRef, useState } from 'react';
import { AlertCircle, X } from 'lucide-react';
import { errorMessage } from './api';
import { languages } from './copy';

export function useQuery(load, keys, interval) {
  const [result, setResult] = useState({ data: null, error: null, loading: true });
  useEffect(() => {
    let current = true;
    let pending = false;
    setResult({ data: null, error: null, loading: true });
    function refresh() {
      if (pending) return;
      pending = true;
      Promise.resolve().then(load).then(
        data => { if (current) setResult({ data, error: null, loading: false }); },
        error => { if (current) setResult({ data: null, error, loading: false }); },
      ).finally(() => { pending = false; });
    }
    refresh();
    const timer = interval && setInterval(() => {
      if (!document.hidden) refresh();
    }, interval);
    return () => { current = false; clearInterval(timer); };
  }, keys);
  return result;
}

export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const locked = useRef(false);
  async function run(action) {
    if (locked.current) return;
    locked.current = true;
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (failure) {
      setError(failure);
    } finally {
      locked.current = false;
      setBusy(false);
    }
  }
  return { busy, error, run };
}

export function ErrorMessage({ error, t }) {
  if (!error) return null;
  const message = errorMessage(error, t);
  return <p className="message error" role="alert"><AlertCircle size={17} />{message}</p>;
}

export function LoadState({ result, t, retry }) {
  if (result.loading) return <p className="message" role="status">{t('loading')}</p>;
  if (!result.error) return null;
  return <div>
    <ErrorMessage error={result.error} t={t} />
    {retry && <button type="button" className="button secondary" onClick={retry}>{t('retry')}</button>}
  </div>;
}

export function Dialog({ title, t, close, children, wide }) {
  const dialog = useRef(null);
  useEffect(() => {
    const element = dialog.current;
    const trigger = document.activeElement;
    element.showModal();
    return () => {
      element.close();
      if (trigger instanceof HTMLElement && trigger.isConnected) trigger.focus();
    };
  }, []);
  return <dialog
    ref={dialog}
    className={'dialog glass' + (wide ? ' wide' : '')}
    aria-label={title}
    onCancel={event => { event.preventDefault(); close(); }}
    onClick={event => {
      if (event.target !== event.currentTarget) return;
      const { left, right, top, bottom } = event.currentTarget.getBoundingClientRect();
      if (event.clientX < left || event.clientX > right || event.clientY < top || event.clientY > bottom) close();
    }}
  >
    <header className="dialog-header">
      <h2>{title}</h2>
      <button className="icon-button" type="button" onClick={close} aria-label={t('close')}><X size={20} /></button>
    </header>
    {children}
  </dialog>;
}

export function Confirm({ t, label, close, action, danger }) {
  const { run, busy, error } = useAction();
  return <Dialog t={t} title={label} close={close}>
    <p className="subtle">{t('confirmAction')}</p>
    <ErrorMessage error={error} t={t} />
    <div className="form-actions">
      <button type="button" className="button secondary" onClick={close}>{t('back')}</button>
      <button type="button" className={'button ' + (danger ? 'danger' : 'primary')} disabled={busy} onClick={() => run(action)}>
        {busy ? t('loading') : t('confirm')}
      </button>
    </div>
  </Dialog>;
}

export function Field({ label, children, className = '' }) {
  const labelId = useId();
  return <label className={'field ' + className}>
    <span id={labelId}>{label}</span>
    {cloneElement(children, { 'aria-labelledby': labelId })}
  </label>;
}

export function TranslationFields({ label, name, value = {}, required, details }) {
  const fields = <div className="translations">
    {languages.map(([code, language]) => (
      <Field key={code} label={language}>
        <input name={name + '_' + code} defaultValue={value[code] || ''} required={required} />
      </Field>
    ))}
  </div>;
  if (details) return <details className="translation-editor"><summary>{label}</summary>{fields}</details>;
  return <fieldset className="translation-editor"><legend>{label}</legend>{fields}</fieldset>;
}

export function readTranslations(form, name) {
  const result = Object.fromEntries(languages.map(([code]) => [code, String(form.get(name + '_' + code) ?? '').trim()]));
  return Object.values(result).some(Boolean) ? result : undefined;
}

export function PageHeader({ title, subtitle, children }) {
  return <div className="page-heading">
    <div><h1>{title}</h1>{subtitle && <p className="subtle">{subtitle}</p>}</div>
    {children && <div className="heading-actions">{children}</div>}
  </div>;
}

export function Empty({ icon: Icon, children }) {
  return <div className="empty">{Icon && <Icon size={26} strokeWidth={1.5} />}<p>{children}</p></div>;
}

export function Status({ status, t }) {
  return <span className={'status ' + status}><span />{t(status)}</span>;
}

export function Segmented({ options, value, onChange, label }) {
  return <div className="segmented" role="group" aria-label={label}>
    {options.map(({ value: key, label: text, icon: Icon }) => (
      <button key={key} type="button" title={text} aria-label={text} aria-pressed={value === key} onClick={() => onChange(key)}>
        {Icon ? <Icon size={19} /> : text}
      </button>
    ))}
  </div>;
}

export function RoomInput({ rooms, t, name = 'space', defaultValue = '', value, onChange }) {
  const props = { name, required: true, onChange, ...(value === undefined ? { defaultValue } : { value }) };
  const selected = Number(value ?? defaultValue);
  const choices = rooms.filter(room => room.is_active !== false || selected === room.id);
  return <Field label={choices.length ? t('room') : t('roomId')}>
    {choices.length && (!selected || choices.some(room => room.id === selected))
      ? <select {...props}>
        <option value="">{t('selectRoom')}</option>
        {choices.map(room => <option key={room.id} value={room.id}>{room.name}</option>)}
      </select>
      : <input {...props} type="number" min="1" step="1" inputMode="numeric" />}
  </Field>;
}
