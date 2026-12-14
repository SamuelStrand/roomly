import { useState } from 'react';
import { Archive, Bell, CheckCheck, Mail, Plus } from 'lucide-react';
import { dateLabel } from './time';
import { Confirm, Dialog, Empty, ErrorMessage, Field, LoadState, PageHeader, Segmented, TranslationFields, readTranslations, useAction, useQuery } from './ui';

function ComposeNotice({ api, t, close, changed }) {
  const action = useAction();
  return <Dialog title={t('add')} t={t} close={close} wide>
    <form onSubmit={event => {
      event.preventDefault();
      const data = new FormData(event.currentTarget);
      action.run(async () => {
        await api.request('notifications/', 'POST', {
          booking: Number(data.get('booking')),
          recipient: Number(data.get('recipient')),
          message_translations: readTranslations(data, 'message'),
        });
        close();
        changed('saved');
      });
    }}>
      <div className="form-grid">
        <Field label={t('booking')}><input type="number" min="1" name="booking" required /></Field>
        <Field label={t('recipient')}><input type="number" min="1" name="recipient" required /></Field>
      </div>
      <TranslationFields label={t('message')} name="message" required />
      <ErrorMessage error={action.error} t={t} />
      <div className="form-actions"><button className="button primary" disabled={action.busy} type="submit">{t('save')}</button></div>
    </form>
  </Dialog>;
}

export default function Inbox({ api, t, language, can, emailEnabled, revision, changed }) {
  const result = useQuery(() => api.list('notifications/'), [api, revision], 10000);
  const action = useAction();
  const [filter, setFilter] = useState('all');
  const [modal, setModal] = useState(null);
  const detail = useQuery(
    () => modal?.type === 'detail' ? api.request('notifications/' + modal.item.id + '/') : null,
    [api, modal, revision],
  );
  const unread = result.data?.filter(item => !item.is_read) || [];
  const items = filter === 'unread' ? unread : result.data;
  const close = () => setModal(null);
  const selected = detail.data || modal?.item;
  const canCompose = can('notifications.add_notification');

  async function markAll() {
    await api.request('notifications/mark-all-read/', 'POST');
    changed('saved');
  }

  return <>
    <PageHeader title={t('inbox')}>
      {canCompose && <button type="button" className="button secondary" onClick={() => setModal({ type: 'compose' })}><Plus size={17} />{t('add')}</button>}
      <button type="button" className="button secondary" disabled={!unread.length || action.busy} onClick={() => action.run(markAll)}><CheckCheck size={18} />{t('readAll')}</button>
      {emailEnabled && <button type="button" className="button secondary" disabled={!unread.length || action.busy} onClick={() => action.run(async () => {
        await api.request('notifications/digest/', 'POST');
        changed('queued');
      })}><Mail size={17} />{t('digest')}</button>}
    </PageHeader>
    <Segmented value={filter} onChange={setFilter} label={t('inbox')} options={[
      { value: 'all', label: t('all') }, { value: 'unread', label: t('unread') + ' · ' + unread.length },
    ]} />
    <ErrorMessage error={action.error} t={t} />
    <LoadState result={result} t={t} retry={changed} />
    {items && (items.length ? <div className="record-list">
      {items.map(item => <button type="button" className={'record notice' + (!item.is_read ? ' is-unread' : '')} key={item.id} onClick={() => setModal({ type: 'detail', item })}>
        <span className="record-icon"><Bell size={20} /></span>
        <span className="record-copy"><strong>{item.message}</strong><span>{dateLabel(item.created_at, language)} · {t('booking')} #{item.booking}</span></span>
        {!item.is_read && <span className="unread-dot" aria-label={t('unread')} />}
      </button>)}
    </div> : <Empty icon={Bell}>{t('emptyInbox')}</Empty>)}
    {modal?.type === 'compose' && <ComposeNotice api={api} t={t} close={close} changed={changed} />}
    {modal?.type === 'detail' && <Dialog title={t('inbox')} t={t} close={close}>
      <p>{selected.message}</p>
      <p className="subtle">{t('booking')} #{selected.booking}</p>
      <ErrorMessage error={detail.error || action.error} t={t} />
      <div className="form-actions">
        <button type="button" className="button secondary" disabled={action.busy} onClick={() => setModal({ type: 'archive', item: selected })}><Archive size={17} />{t('archive')}</button>
        <button type="button" className="button primary" disabled={action.busy} onClick={() => action.run(async () => {
          await api.request('notifications/' + selected.id + '/', 'PATCH', { is_read: !selected.is_read });
          close();
          changed('saved');
        })}>{t(selected.is_read ? 'unreadOne' : 'readOne')}</button>
      </div>
    </Dialog>}
    {modal?.type === 'archive' && <Confirm t={t} label={t('archive')} close={close} danger action={async () => {
      await api.request('notifications/' + selected.id + '/', 'DELETE');
      close();
      changed('archived');
    }} />}
  </>;
}
