import { useEffect, useState } from 'react';
import { ArrowUpRight, BarChart3, Database, Download, Plus } from 'lucide-react';
import { Bookings } from './bookings';
import { addDays, dateLabel, inputDateTime } from './time';
import { Confirm, Dialog, Empty, ErrorMessage, Field, LoadState, PageHeader, TranslationFields, readTranslations, useAction, useQuery } from './ui';

const relation = (key, label, source) => ({ key, label, type: 'relation', source });
const translated = (key, label) => ({ key, label, type: 'translation' });
const fields = {
  spaces: { label: 'rooms', permission: ['spaces', 'space'], inputs: [
    translated('name', 'name'), relation('building', 'building', 'buildings'), relation('space_type', 'type', 'types'),
    { key: 'number', label: 'number' }, { key: 'floor', label: 'floor', type: 'number' },
    { key: 'capacity', label: 'capacity', type: 'number', min: 1 }, { key: 'is_active', label: 'active', type: 'checkbox' },
  ] },
  buildings: { label: 'buildings', permission: ['spaces', 'building'], inputs: [translated('name', 'name')] },
  'space-types': { label: 'types', permission: ['spaces', 'spacetype'], inputs: [translated('name', 'name')] },
  equipment: { label: 'equipment', permission: ['spaces', 'equipment'], inputs: [translated('name', 'name')] },
  'space-equipment': { label: 'equipmentLinks', permission: ['spaces', 'spaceequipment'], inputs: [
    relation('space', 'room', 'rooms'), relation('equipment', 'equipment', 'equipment'),
  ] },
  'opening-hours': { label: 'hours', permission: ['schedules', 'openinghours'], inputs: [
    { ...relation('space', 'room', 'rooms'), immutable: true },
    { key: 'weekday', label: 'day', type: 'weekday', immutable: true },
    { key: 'opens_at', label: 'opens', type: 'time' }, { key: 'closes_at', label: 'closes', type: 'time' },
  ] },
  'blocked-periods': { label: 'blockedPeriods', permission: ['schedules', 'blockedperiod'], inputs: [
    relation('space', 'room', 'rooms'),
    { key: 'start_time', label: 'start', type: 'datetime-local' }, { key: 'end_time', label: 'end', type: 'datetime-local' },
    { key: 'reason', label: 'reason', maxLength: 255 },
  ] },
  users: { label: 'users', inputs: [
    { key: 'full_name', label: 'fullName' }, { key: 'email', label: 'email', type: 'email' },
    { key: 'phone', label: 'phone', type: 'tel', optional: true }, { key: 'identity_number', label: 'identity', optional: true },
    { key: 'role', label: 'role', type: 'role' },
    { key: 'password', label: 'password', type: 'password', createOnly: true },
  ] },
};

function recordPermission(resource, verb, can, administrator) {
  if (resource === 'users') return administrator;
  const [app, model] = fields[resource].permission;
  return can(app + '.' + verb + '_' + model);
}

export function managementTabs(can, administrator) {
  return ['review', ...Object.keys(fields), 'inventory'].filter(resource => {
    if (resource === 'review') return can('bookings.view_booking') || can('bookings.change_booking');
    if (resource === 'inventory') return can('spaces.view_space');
    return ['view', 'add', 'change', 'delete'].some(verb => recordPermission(resource, verb, can, administrator));
  });
}

function weekLabel(day, language) {
  return dateLabel(addDays('2026-01-05', Number(day)), language, { weekday: 'long' });
}

function referenceLabel(list, id, label) {
  const value = list?.find(row => row.id === id);
  return value?.name ?? label + ' #' + id;
}

function displayValue(row, input, catalog, t, language) {
  const value = row[input.key];
  if (value === undefined || value === null || value === '') return '—';
  if (input.type === 'role') return row.role_label || t(value);
  if (input.type === 'relation') return referenceLabel(catalog?.[input.source], value, t(input.label));
  if (input.type === 'weekday') return row.weekday_label || weekLabel(value, language);
  if (input.type === 'checkbox') return t(value ? 'active' : 'disabled');
  if (input.type === 'time') return value.slice(0, 5);
  if (input.type === 'datetime-local') return inputDateTime(value).replace('T', ' ');
  return value;
}

function RecordInput({ input, row, catalog, t, language }) {
  const { key, label, type } = input;
  const value = row?.[key];
  if (type === 'translation') return <TranslationFields
    name={key} label={t(label)} required={!row} value={row?.[key + '_translations']} details={Boolean(row)}
  />;
  const refs = catalog?.[input.source];
  return <Field label={t(label)}>
    {type === 'weekday' ? <select name={key} defaultValue={value ?? 0} disabled={row && input.immutable}>
      {Array.from({ length: 7 }, (_, day) => <option key={day} value={day}>{weekLabel(day, language)}</option>)}
    </select> : type === 'role' ? <select name={key} defaultValue={value ?? 'student'}>
      {['student', 'teacher', 'headman', 'moderator'].map(role => <option key={role} value={role}>{t(role)}</option>)}
    </select> : type === 'relation' && refs?.length && (!value || refs.some(item => item.id === value)) ?
      <select name={key} defaultValue={value ?? ''} disabled={row && input.immutable} required>
        <option value="">{t(label)}</option>
        {refs.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select> : type === 'checkbox' ? <input name={key} type="checkbox" defaultChecked={value ?? true} /> :
      <input name={key} type={type === 'relation' ? 'number' : type ?? 'text'}
        defaultValue={type === 'datetime-local' ? inputDateTime(value) : value ?? ''}
        required={!input.optional} disabled={row && input.immutable}
        min={type === 'relation' ? 1 : input.min} minLength={type === 'password' ? 8 : undefined}
        maxLength={input.maxLength} autoComplete={type === 'password' ? 'new-password' : undefined} />}
  </Field>;
}

function RecordEditor({ resource, api, row, catalog, t, language, close, changed }) {
  const config = fields[resource];
  const inputs = config.inputs.filter(input => !row || !input.createOnly);
  const { run, busy, error } = useAction();
  return <Dialog t={t} title={t(row ? 'edit' : 'add') + ' · ' + t(config.label)} close={close} wide>
    <form onSubmit={event => {
      event.preventDefault();
      const data = new FormData(event.currentTarget);
      const body = {};
      for (const input of inputs) {
        const { key, type } = input;
        if (row && input.immutable) continue;
        if (type === 'translation') {
          const translations = readTranslations(data, key);
          if (translations) body[key + '_translations'] = translations;
        } else if (type === 'checkbox') {
          body[key] = data.has(key);
        } else if (['relation', 'number', 'weekday'].includes(type)) {
          body[key] = Number(data.get(key));
        } else if (type === 'datetime-local') {
          const local = data.get(key);
          body[key] = local + (local.length === 16 ? ':00' : '') + '+05:00';
        } else {
          body[key] = data.get(key);
        }
      }
      run(async () => {
        await api.request(row ? resource + '/' + row.id + '/' : resource + '/', row ? 'PATCH' : 'POST', body);
        close();
        changed('saved');
      });
    }}>
      <div className="form-grid record-editor">
        {inputs.map(input => <RecordInput key={input.key} input={input} row={row} catalog={catalog} t={t} language={language} />)}
      </div>
      <ErrorMessage error={error} t={t} />
      <div className="form-actions"><button type="submit" className="button primary" disabled={busy}>{t('save')}</button></div>
    </form>
  </Dialog>;
}

function Records({ resource, api, t, catalog, language, revision, changed, can, administrator }) {
  const [modal, setModal] = useState(null);
  const config = fields[resource];
  const permission = verb => recordPermission(resource, verb, can, administrator);
  const canSee = fields[resource].permission?.[0] !== 'schedules' || permission('view');
  const result = useQuery(() => canSee ? api.list(resource + '/') : null, [api, resource, revision, canSee]);
  const detail = useQuery(
    () => modal?.type === 'detail' ? api.request(resource + '/' + modal.row.id + '/') : null,
    [api, resource, modal, revision],
  );
  const close = () => setModal(null);
  const editorRow = detail.data || modal?.row;
  const archive = resource === 'users';
  const listFields = config.inputs.filter(input => !input.createOnly).slice(0, 3);

  return <>
    <div className="section-heading">
      <h2>{t(config.label)}</h2>
      {permission('add') && <button className="button primary" type="button" onClick={() => setModal({ type: 'create' })}><Plus size={18} />{t('add')}</button>}
    </div>
    <LoadState result={result} t={t} retry={changed} />
    {result.data && (result.data.length ? <div className="record-list records-compact">
      {result.data.map(row => <button className="record" key={row.id} type="button" onClick={() => setModal({ type: 'detail', row })}>
        <span className="record-icon"><Database size={18} /></span>
        <span className="record-copy">
          <strong>{displayValue(row, listFields[0], catalog, t, language)}</strong>
          <span>{['#' + row.id, ...listFields.slice(1).map(input => displayValue(row, input, catalog, t, language))].join(' · ')}</span>
        </span>
        <ArrowUpRight className="record-arrow" size={18} />
      </button>)}
    </div> : <Empty icon={Database}>{t('empty')}</Empty>)}
    {modal?.type === 'detail' && <Dialog t={t} title={t(config.label) + ' #' + editorRow.id} close={close}>
      <ErrorMessage error={detail.error} t={t} />
      <dl className="details">{config.inputs.filter(input => !input.createOnly).map(input => <div key={input.key}>
        <dt>{t(input.label)}</dt><dd>{displayValue(editorRow, input, catalog, t, language)}</dd>
      </div>)}</dl>
      {!detail.error && <div className="form-actions">
        {permission('delete') && <button className="button secondary" type="button" onClick={() => setModal({ type: 'delete', row: editorRow })}>{t(archive ? 'archive' : 'remove')}</button>}
        {permission('change') && <button className="button primary" type="button" onClick={() => setModal({ type: 'edit', row: editorRow })}>{t('edit')}</button>}
      </div>}
    </Dialog>}
    {['create', 'edit'].includes(modal?.type) && <RecordEditor resource={resource} api={api} row={modal.row} catalog={catalog} t={t} language={language} close={close} changed={changed} />}
    {modal?.type === 'delete' && <Confirm t={t} label={t(archive ? 'archive' : 'remove')} close={close} danger action={async () => {
      await api.request(resource + '/' + modal.row.id + '/', 'DELETE');
      close();
      changed(archive ? 'archived' : 'saved');
    }} />}
  </>;
}

function Inventory({ api, t, revision, can, catalog }) {
  const usage = useQuery(() => api.request('spaces/usage-summary/'), [api, revision]);
  const canAudit = can('schedules.view_openinghours');
  const hours = useQuery(() => canAudit ? api.list('opening-hours/') : null, [api, revision, canAudit]);
  const action = useAction();
  const [job, setJob] = useState(null);
  const [jobError, setJobError] = useState(null);

  const jobPath = job ? 'spaces/exports/' + encodeURIComponent(job.job_id) + '/' : '';
  useEffect(() => {
    if (job?.status !== 'queued' || jobError) return undefined;
    let current = true;
    const timer = setTimeout(async () => {
      try {
        const result = await api.request(jobPath);
        if (current) setJob(result);
      } catch (error) {
        if (current) setJobError(error);
      }
    }, 1500);
    return () => { current = false; clearTimeout(timer); };
  }, [api, job, jobError, jobPath]);

  const rows = usage.data?.rooms ?? [];
  const max = Math.max(1, ...rows.map(row => row.bookings));
  const withoutHours = hours.data && catalog?.rooms.filter(room => room.is_active !== false && !hours.data.some(entry => entry.space === room.id));
  return <div className="inventory-grid">
    <section className="surface account-card">
      <h2><BarChart3 size={20} />{t('usage')}</h2>
      <p className="subtle">{t('usageWindow')}</p>
      <LoadState result={usage} t={t} />
      {usage.data && (rows.length ? <div className="usage-chart">
        {rows.map(row => <div key={row.space}>
          <div><span>{catalog?.rooms.find(room => room.id === row.space)?.name || t('room') + ' ' + row.number}</span><strong>{row.bookings}</strong></div>
          <div className="chart-track"><span style={{ width: (row.bookings / max * 100) + '%' }} /></div>
        </div>)}
      </div> : <Empty icon={BarChart3}>{t('empty')}</Empty>)}
    </section>
    <div className="account-side">
      <section className="surface account-card">
        <h2><Download size={20} />{t('export')}</h2>
        <form onSubmit={event => {
          event.preventDefault();
          const inclusion = new FormData(event.currentTarget).has('include_inactive');
          action.run(async () => {
            setJobError(null);
            setJob(await api.request('spaces/exports/', 'POST', inclusion ? {} : { is_active: true }));
          });
        }}>
          <label className="check-row"><input type="checkbox" name="include_inactive" />{t('includeInactive')}</label>
          <button type="submit" className="button primary" disabled={action.busy}>{t('export')}</button>
        </form>
        <ErrorMessage error={action.error || jobError} t={t} />
        {job && <div className="form-actions">
          {job.status === 'queued' && !jobError && <p className="subtle" role="status">{t('exportQueued')}</p>}
          {job.status === 'failed' && <p className="message error" role="alert">{t('exportFailed')}</p>}
          {job.status === 'ready' && <a className="button secondary" href={'/api/v1/' + jobPath + 'download/'}><Download size={16} />{t('download')}</a>}
        </div>}
      </section>
      {canAudit && <section className="surface account-card">
        <h2>{t('audit')}</h2>
        <LoadState result={hours} t={t} />
        {withoutHours && (withoutHours.length ? <ul>{withoutHours.map(room => <li key={room.id}>{room.name}</li>)}</ul> : <p className="subtle">{t('empty')}</p>)}
      </section>}
    </div>
  </div>;
}

export default function Manage({ api, t, catalog, language, user, can, administrator, tabs, revision, changed }) {
  const [tab, setTab] = useState('review');
  const active = tabs.includes(tab) ? tab : tabs[0];
  if (!active) return <Empty>{t('denied')}</Empty>;
  return <>
    <PageHeader title={t('manage')} />
    <div className="manage-layout">
      <nav className="manage-nav" aria-label={t('manage')}>
        {tabs.map(key => (
          <button type="button" key={key} aria-pressed={active === key} onClick={() => setTab(key)}>{t(fields[key]?.label || key)}</button>
        ))}
      </nav>
      <section className="manage-content">
        {active === 'review' ? <Bookings api={api} t={t} language={language} user={user} can={can} rooms={catalog?.rooms || []} revision={revision} changed={changed} review /> :
          active === 'inventory' ? <Inventory api={api} t={t} catalog={catalog} can={can} revision={revision} /> :
            <Records key={active} resource={active} api={api} t={t} catalog={catalog} language={language} revision={revision} changed={changed} can={can} administrator={administrator} />}
      </section>
    </div>
  </>;
}
