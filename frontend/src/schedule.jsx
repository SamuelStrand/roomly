import { useEffect, useState } from 'react';
import { CalendarDays, ChevronLeft, ChevronRight, Clock3, Mail, Plus } from 'lucide-react';
import { queryPath } from './api';
import { addDays, campusDate, campusTime, dateLabel } from './time';
import { Empty, ErrorMessage, LoadState, PageHeader, RoomInput, useAction, useQuery } from './ui';
import { RoomBooking } from './bookings';

export default function Schedule({ api, t, language, rooms, defaultRoom, can, emailEnabled, changed, revision }) {
  const [room, setRoom] = useState(defaultRoom || rooms[0]?.id || '');
  const [start, setStart] = useState(campusDate());
  const [bookingDate, setBookingDate] = useState(null);
  const action = useAction();
  const firstRoom = rooms[0]?.id;
  useEffect(() => {
    if (!defaultRoom && firstRoom) setRoom(current => current || firstRoom);
  }, [defaultRoom, firstRoom]);
  const endpoint = 'schedules/rooms/' + room + '/timetable/';
  const result = useQuery(
    () => room ? api.request(queryPath(endpoint, { start, days: 7 })) : null,
    [api, room, start, revision],
  );
  const showEmail = emailEnabled && can('schedules.view_openinghours');

  return <>
    <PageHeader title={t('schedule')} subtitle={t('timezone')} />
    <div className="schedule-toolbar">
      <RoomInput rooms={rooms} t={t} value={room} onChange={event => setRoom(event.target.value)} />
      <div className="week-nav">
        <button type="button" className="icon-button" aria-label={t('previous')} onClick={() => setStart(addDays(start, -7))}><ChevronLeft size={19} /></button>
        <strong>{dateLabel(start, language)} – {dateLabel(addDays(start, 6), language)}</strong>
        <button type="button" className="icon-button" aria-label={t('next')} onClick={() => setStart(addDays(start, 7))}><ChevronRight size={19} /></button>
        <button type="button" className="button secondary" onClick={() => setStart(campusDate())}>{t('today')}</button>
      </div>
      {showEmail && room && <button type="button" className="button secondary" disabled={action.busy} onClick={() => action.run(async () => {
        await api.request(endpoint + 'email/', 'POST', { start, days: 7 });
        changed('queued');
      })}><Mail size={17} />{t('emailSchedule')}</button>}
    </div>
    <ErrorMessage error={action.error} t={t} />
    {room && <LoadState result={result} t={t} retry={changed} />}
    {!room && <Empty icon={CalendarDays}>{t('selectRoom')}</Empty>}
    {result.data && <div className="week-grid">
      {result.data.days.map(day => <article key={day.date} className={'day-card ' + (day.date === campusDate() ? 'is-today' : '')}>
        <p>{dateLabel(day.date, language, { weekday: 'short' })}</p>
        <h2>{dateLabel(day.date, language, { day: 'numeric' })}</h2>
        {day.opening ? <>
          <div className="day-hours"><Clock3 size={14} />{day.opening.opens_at.slice(0, 5)}–{day.opening.closes_at.slice(0, 5)}</div>
          {day.blocked_periods.map((block, index) => <div className="day-block" key={block.start_time + index}>
            <strong>{t('blocked')}</strong>
            {campusTime(block.start_time)}–{campusDate(block.end_time) > day.date ? '24:00' : campusTime(block.end_time)}
          </div>)}
          {day.date >= campusDate() && <button type="button" className="link-button day-book" onClick={() => setBookingDate(day.date)}><Plus size={15} />{t('book')}</button>}
        </> : <div className="day-hours closed"><Clock3 size={14} />{t('closed')}</div>}
      </article>)}
    </div>}
    {bookingDate && <RoomBooking
      api={api} t={t} rooms={rooms} space={room} date={bookingDate}
      close={() => setBookingDate(null)} onSaved={message => { setBookingDate(null); changed(message); }}
    />}
  </>;
}
