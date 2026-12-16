import { useState } from 'react';
import { ArrowUpRight, CalendarDays, Clock3, Plus } from 'lucide-react';
import { ApiError, queryPath } from './api';
import { addDays, campusDate, campusTime, dateLabel, timeValue } from './time';
import {
  Confirm, Dialog, Empty, ErrorMessage, Field, LoadState, PageHeader,
  RoomInput, Segmented, Status, useAction, useQuery,
} from './ui';

const statuses = ['pending', 'approved', 'rejected', 'cancelled', 'completed'];
const active = ['pending', 'approved'];
const slotFields = ['space', 'date', 'start', 'end'];

export function apiDateRange(date, start, end) {
  return { start: timeValue(date, start), end: timeValue(date, end) };
}

export function RoomBooking({ api, t, date, rooms, space, suggestedSlot, existing, close, onSaved }) {
  const { run, busy, error } = useAction();
  const [availability, setAvailability] = useState(null);
  const [checkError, setCheckError] = useState(null);
  const [checking, setChecking] = useState(false);
  const [formVersion, setFormVersion] = useState(0);
  function collect(form) {
    const data = new FormData(form);
    const day = data.get('date');
    const start = data.get('start');
    const end = data.get('end');
    const roomId = Number(data.get('space'));
    const timeChanged = !existing || day !== campusDate(existing.start_time)
      || start !== campusTime(existing.start_time) || end !== campusTime(existing.end_time);
    const interval = timeChanged ? apiDateRange(day, start, end) : { start: existing.start_time, end: existing.end_time };
    const slotChanged = timeChanged || roomId !== existing?.space;
    if (slotChanged && (!(Date.parse(interval.start) < Date.parse(interval.end)) || Date.parse(interval.start) <= Date.now())) {
      throw new ApiError(400, { detail: t('invalidTime') });
    }
    return { data, interval, roomId, timeChanged };
  }

  async function check(form) {
    const fields = slotFields.map(field => form.elements[field]);
    if (checking || fields.some(field => !field.reportValidity())) return;
    setChecking(true);
    setCheckError(null);
    try {
      const { interval, roomId } = collect(form);
      const result = await api.request(queryPath('bookings/availability/', { space: roomId, ...interval }));
      setAvailability({ ...result, formVersion });
    } catch (failure) {
      setCheckError({ failure, formVersion });
    } finally {
      setChecking(false);
    }
  }

  return <Dialog t={t} close={close} title={t(existing ? 'edit' : 'newBooking')}>
    <form onChange={event => {
      if (slotFields.includes(event.target.name)) setFormVersion(version => version + 1);
    }} onSubmit={event => {
      event.preventDefault();
      const form = event.currentTarget;
      run(async () => {
        const { data, interval, roomId, timeChanged } = collect(form);
        const purpose = data.get('purpose').trim();
        const body = {};
        if (roomId !== existing?.space) body.space = roomId;
        if (timeChanged) Object.assign(body, { start_time: interval.start, end_time: interval.end });
        if (purpose !== existing?.purpose) body.purpose = purpose;
        if (!Object.keys(body).length) return close();
        await api.request(existing ? 'bookings/' + existing.id + '/' : 'bookings/', existing ? 'PATCH' : 'POST', body);
        onSaved(existing ? 'saved' : 'created');
      });
    }}>
      <div className="form-grid">
        <RoomInput rooms={rooms} t={t} defaultValue={existing?.space ?? space} />
        <Field label={t('date')}><input type="date" name="date" required min={existing ? undefined : campusDate()} defaultValue={existing ? campusDate(existing.start_time) : date || addDays(campusDate(), 1)} /></Field>
        <Field label={t('start')}><input type="time" name="start" required defaultValue={existing ? campusTime(existing.start_time) : suggestedSlot?.start || '10:00'} /></Field>
        <Field label={t('end')}><input type="time" name="end" required defaultValue={existing ? campusTime(existing.end_time) : suggestedSlot?.end || '11:00'} /></Field>
      </div>
      <p className="form-note"><Clock3 size={14} />{t('timezone')}</p>
      <Field label={t('purpose')}><input name="purpose" required maxLength={255} defaultValue={existing?.purpose ?? ''} /></Field>
      {availability?.formVersion === formVersion && <p className={'message ' + (availability.available ? 'success' : 'error')} role="status">
        {t(availability.available ? 'available' : 'unavailable')}
        {availability.reasons?.length > 0 && ' ' + availability.reasons.map(t).join(' ')}
      </p>}
      <ErrorMessage error={checkError?.formVersion === formVersion ? checkError.failure : null} t={t} />
      <ErrorMessage error={error} t={t} />
      <div className="form-actions">
        {!existing && <button type="button" className="button secondary" disabled={checking || busy} onClick={event => check(event.currentTarget.form)}>{t(checking ? 'loading' : 'availability')}</button>}
        <button type="submit" className="button primary" disabled={busy}>{t(busy ? 'loading' : existing ? 'save' : 'submit')}</button>
      </div>
    </form>
  </Dialog>;
}

function RejectBooking({ api, t, item, close, finished }) {
  const action = useAction();
  return <Dialog t={t} title={t('reject')} close={close}>
    <form onSubmit={event => {
      event.preventDefault();
      const data = new FormData(event.currentTarget);
      action.run(async () => {
        await api.request('bookings/' + item.id + '/reject/', 'POST', {
          rejection_reason: data.get('reason').trim(),
        });
        finished();
      });
    }}>
      <Field label={t('reason')}><textarea name="reason" rows={3} required /></Field>
      <ErrorMessage error={action.error} t={t} />
      <div className="form-actions"><button type="submit" className="button danger" disabled={action.busy}>{t('reject')}</button></div>
    </form>
  </Dialog>;
}

export function Bookings({ api, t, language, rooms, user, can, revision, changed, review = false }) {
  const result = useQuery(() => api.list('bookings/'), [api, revision], 10000);
  const [filter, setFilter] = useState(review ? 'pending' : 'all');
  const [modal, setModal] = useState(null);
  const detail = useQuery(
    () => modal?.type === 'detail' ? api.request('bookings/' + modal.item.id + '/') : null,
    [api, modal, revision],
  );
  const items = result.data?.filter(item => (review || item.user === user.id) && (filter === 'all' || item.status === filter))
    .sort((first, second) => Date.parse(second.start_time) - Date.parse(first.start_time));
  const close = () => setModal(null);
  function saved(message = 'saved') {
    close();
    changed(message);
  }
  const roomName = id => rooms.find(room => room.id === id)?.name || t('room') + ' #' + id;
  const selected = detail.data ?? modal?.item;
  const reviewing = review && can('bookings.change_booking');
  const ownsBooking = selected?.user === user.id;
  const canEdit = selected?.status === 'pending' && (ownsBooking || reviewing);
  const started = Date.parse(selected?.start_time) <= Date.now();
  const canCancel = active.includes(selected?.status) && (reviewing && !ownsBooking || !started && (ownsBooking || reviewing));
  const canArchive = (!active.includes(selected?.status) || canCancel)
    && (ownsBooking || review && can('bookings.delete_booking'));

  return <>
    <PageHeader title={t(review ? 'review' : 'bookings')} subtitle={t('timezone')}>
      {!review && <button type="button" className="button primary" onClick={() => setModal({ type: 'create' })}><Plus size={18} />{t('newBooking')}</button>}
    </PageHeader>
    <Segmented label={t('status')} value={filter} onChange={setFilter} options={['all', ...statuses].map(value => ({ value, label: t(value) }))} />
    <LoadState result={result} t={t} retry={changed} />
    {items && (items.length ? <div className="record-list">
      {items.map(item => <button key={item.id} type="button" className="record" onClick={() => setModal({ type: 'detail', item })}>
        <span className="record-icon"><CalendarDays size={20} /></span>
        <span className="record-copy">
          <strong>{item.purpose}</strong>
          <span>{roomName(item.space)} · {dateLabel(item.start_time, language)} · {campusTime(item.start_time)}–{campusTime(item.end_time)}</span>
        </span>
        <Status status={item.status} t={t} /><ArrowUpRight className="record-arrow" size={18} />
      </button>)}
    </div> : <Empty icon={CalendarDays}>{t('emptyBookings')}</Empty>)}

    {modal?.type === 'detail' && <Dialog title={selected.purpose} t={t} close={close}>
      <ErrorMessage error={detail.error} t={t} />
      <div className="booking-detail">
        <Status status={selected.status} t={t} />
        <dl className="details">
          <div><dt>{t('room')}</dt><dd>{roomName(selected.space)}</dd></div>
          <div><dt>{t('date')}</dt><dd>{dateLabel(selected.start_time, language, { dateStyle: 'long' })}</dd></div>
          <div><dt>{t('start')}</dt><dd>{campusTime(selected.start_time)}–{campusTime(selected.end_time)}</dd></div>
          {review && <div><dt>{t('account')}</dt><dd>#{selected.user}</dd></div>}
          {selected.rejection_reason && <div><dt>{t('reason')}</dt><dd>{selected.rejection_reason}</dd></div>}
        </dl>
      </div>
      {!detail.error && <div className="form-actions">
        {canEdit && <button className="button secondary" type="button" onClick={() => setModal({ type: 'edit', item: selected })}>{t('edit')}</button>}
        {reviewing && selected.status === 'pending' && <>
          {!started && <button className="button primary" type="button" onClick={() => setModal({ type: 'approve', item: selected })}>{t('approve')}</button>}
          <button className="button secondary" type="button" onClick={() => setModal({ type: 'reject', item: selected })}>{t('reject')}</button>
        </>}
        {reviewing && selected.status === 'approved' && Date.parse(selected.end_time) <= Date.now() &&
          <button className="button primary" type="button" onClick={() => setModal({ type: 'complete', item: selected })}>{t('complete')}</button>}
        {canCancel && <button className="button secondary" type="button" onClick={() => setModal({ type: 'cancel', item: selected })}>{t('cancel')}</button>}
        {canArchive &&
          <button className="button secondary" type="button" onClick={() => setModal({ type: 'archive', item: selected })}>{t('archive')}</button>}
      </div>}
    </Dialog>}
    {['create', 'edit'].includes(modal?.type) &&
      <RoomBooking api={api} t={t} rooms={rooms} existing={modal.item} close={close} onSaved={saved} />}
    {modal?.type === 'reject' && <RejectBooking api={api} t={t} item={modal.item} close={close} finished={saved} />}
    {['approve', 'complete', 'cancel', 'archive'].includes(modal?.type) && <Confirm
      t={t} label={t(modal.type)} close={close} danger={['cancel', 'archive'].includes(modal.type)}
      action={async () => {
        const base = 'bookings/' + modal.item.id + '/';
        const archive = modal.type === 'archive';
        await api.request(archive ? base : base + modal.type + '/', archive ? 'DELETE' : 'POST');
        saved(archive ? 'archived' : 'saved');
      }}
    />}
  </>;
}
