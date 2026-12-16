import { useState } from 'react';
import {
  ArrowDown, ArrowRight, ArrowUpRight, Building2, CalendarDays, DoorOpen,
  LayoutGrid, List, Search, UsersRound,
} from 'lucide-react';
import { apiDateRange, RoomBooking } from './bookings';
import { queryPath } from './api';
import { campusDate } from './time';
import { Dialog, Empty, LoadState, Segmented, useQuery } from './ui';

const defaults = { search: '', type: '', people: '', date: '', building: '', equipment: '' };

function roomLabel(room, entries, key) {
  const value = room[key];
  if (typeof value === 'object') return value?.name;
  return entries.find(entry => entry.id === value)?.name;
}

function RoomCard({ room, catalog, t, open }) {
  const building = roomLabel(room, catalog.buildings, 'building');
  const type = roomLabel(room, catalog.types, 'space_type');
  return <article className="room-card">
    <button type="button" className="room-link" onClick={open}>
      <div className="room-photo">
        {room.image ? <img src={room.image} alt="" width="580" height="342" /> : <DoorOpen strokeWidth={1.2} size={54} />}
        {type && <span className="room-type">{type}</span>}
        {room.imageLabel && <span className="image-label">{t(room.imageLabel)}</span>}
      </div>
      <div className="room-info">
        <div className="room-name"><h3>{room.name}</h3><span className="card-arrow"><ArrowUpRight size={19} /></span></div>
        <div className="room-meta">
          <span><Building2 size={15} />{building || '#' + room.number}</span>
          <span><UsersRound size={16} />{room.capacity} {t('people').toLocaleLowerCase()}</span>
        </div>
      </div>
    </button>
  </article>;
}

export default function Explore({ api, t, language, catalog, onBooked, goSchedule, refresh }) {
  const [draft, setDraft] = useState(defaults);
  const [filters, setFilters] = useState(defaults);
  const [layout, setLayout] = useState('grid');
  const [room, setRoom] = useState(null);
  const [booking, setBooking] = useState(false);
  const catalogData = catalog.data;
  const filtered = useQuery(async () => {
    if (!catalogData) return [];
    const matches = catalogData.rooms.filter(item => {
      const term = filters.search.trim().toLocaleLowerCase(language);
      const searchable = [item.name, item.number, roomLabel(item, catalogData.buildings, 'building')].filter(Boolean).join(' ').toLocaleLowerCase(language);
      return item.is_active !== false && searchable.includes(term)
        && (!filters.type || Number(filters.type) === (item.space_type?.id ?? item.space_type))
        && (!filters.building || Number(filters.building) === (item.building?.id ?? item.building))
        && (!filters.people || Number(filters.people) <= item.capacity)
        && (!filters.equipment || item.equipment.some(equipment => equipment.id === Number(filters.equipment)));
    });
    if (!filters.date || !matches.length) return matches;
    const rooms = await Promise.all(matches.map(async candidate => {
      const { days } = await api.request(queryPath('schedules/rooms/' + candidate.id + '/timetable/', { start: filters.date, days: 1 }));
      const day = days[0];
      if (!day?.opening) return null;
      const { opens_at, closes_at } = day.opening;
      const [hour, minute] = opens_at.split(':').map(Number);
      const [lastHour, lastMinute] = closes_at.split(':').map(Number);
      const now = Date.now();
      for (let start = hour * 60 + minute; start + 30 <= lastHour * 60 + lastMinute; start += 30) {
        const time = [Math.floor(start / 60), start % 60].map(part => String(part).padStart(2, '0')).join(':');
        const end = [Math.floor((start + 30) / 60), (start + 30) % 60].map(part => String(part).padStart(2, '0')).join(':');
        const interval = apiDateRange(filters.date, time, end);
        if (Date.parse(interval.start) <= now) continue;
        if ((await api.request(queryPath('bookings/availability/', { space: candidate.id, ...interval }))).available) {
          return { ...candidate, suggestedSlot: { start: time, end } };
        }
      }
      return null;
    }));
    return rooms.filter(Boolean);
  }, [api, catalogData, filters]);
  const update = field => event => setDraft({ ...draft, [field]: event.target.value });
  const open = selected => { setBooking(false); setRoom(selected); };
  const clear = () => { setDraft(defaults); setFilters(defaults); };
  const detailEquipment = room?.equipment.map(item => item.name);

  return <>
    <section className="hero" aria-labelledby="hero-title" data-enter>
      <div className="hero-shade" />
      <div className="hero-content">
        <h1 id="hero-title">{t('title1')}<br />{t('title2')}</h1>
        <p>{t('subtitle')}</p>
        <a href="#explore" className="hero-button" onClick={event => {
          event.preventDefault();
          document.getElementById('campus-spaces')?.scrollIntoView({ block: 'start', behavior: 'smooth' });
        }}>{t('browse')}<ArrowDown size={17} /></a>
      </div>
    </section>

    <form className="search-bar glass" role="search" onSubmit={event => {
      event.preventDefault();
      setFilters({ ...draft });
    }}>
      <label className="search-input"><Search size={21} /><input aria-label={t('search')} placeholder={t('search')} value={draft.search} onChange={update('search')} /></label>
      <label className="search-input"><LayoutGrid size={18} /><select aria-label={t('type')} value={draft.type} onChange={update('type')}>
        <option value="">{t('type')}</option>
        {catalogData?.types.map(type => <option key={type.id} value={type.id}>{type.name}</option>)}
      </select></label>
      <label className="search-input"><UsersRound size={20} /><input aria-label={t('people')} type="number" min="1" placeholder={t('people')} value={draft.people} onChange={update('people')} /></label>
      <label className="search-input date-input"><CalendarDays size={19} /><input aria-label={t('date')} type="date" min={campusDate()} value={draft.date} onChange={update('date')} /></label>
      <button type="submit" className="button primary">{t('find')}<ArrowRight size={17} /></button>
    </form>

    <section id="campus-spaces" className="catalog" aria-labelledby="catalog-title">
      <div className="catalog-heading">
        <div><h2 id="catalog-title">{t('campus')}</h2>
          {catalogData && filtered.data && <p className="subtle" aria-live="polite">{t('spacesFound')} · {filtered.data.length}</p>}
        </div>
        <Segmented value={layout} onChange={setLayout} label={t('campus')} options={[
          { value: 'grid', label: t('grid'), icon: LayoutGrid }, { value: 'list', label: t('list'), icon: List },
        ]} />
      </div>

      <LoadState result={catalog} t={t} retry={refresh} />
      {catalogData && <LoadState result={filtered} t={t} />}
        {catalogData && <div className="catalog-refine">
          <label><span className="sr-only">{t('building')}</span><select value={draft.building} onChange={event => {
            update('building')(event);
            const building = event.target.value;
            setFilters(current => ({ ...current, building }));
          }}><option value="">{t('building')}</option>{catalogData.buildings.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
          <label><span className="sr-only">{t('equipment')}</span><select value={draft.equipment} onChange={event => {
            update('equipment')(event);
            const equipment = event.target.value;
            setFilters(current => ({ ...current, equipment }));
          }}><option value="">{t('equipment')}</option>{catalogData.equipment.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
          {Object.values(draft).some(Boolean) && <button type="button" className="link-button" onClick={clear}>{t('clear')}</button>}
        </div>}
        {catalogData && filtered.data && (filtered.data.length
          ? <div className={'room-grid ' + layout}>{filtered.data.map(item => <RoomCard key={item.id} room={item} catalog={catalogData} t={t} open={() => open(item)} />)}</div>
          : <Empty icon={Search}>{t('noRooms')}</Empty>)}
    </section>

    {room && !booking && <Dialog title={room.name} t={t} close={() => setRoom(null)}>
      {room.image && <img className="room-detail-photo" src={room.image} alt="" />}
      <dl className="details">
        {room.number && <div><dt>{t('number')}</dt><dd>{room.number}</dd></div>}
        {room.capacity && <div><dt>{t('capacity')}</dt><dd>{room.capacity}</dd></div>}
        {room.floor !== undefined && <div><dt>{t('floor')}</dt><dd>{room.floor}</dd></div>}
        {!!detailEquipment?.length && <div><dt>{t('equipment')}</dt><dd>{detailEquipment.join(', ')}</dd></div>}
      </dl>
      {room.source && <a href={room.source} className="link-button" target="_blank" rel="noreferrer">{t('roomSource')}<ArrowUpRight size={15} /></a>}
      <div className="form-actions">
        <button type="button" className="button secondary" onClick={() => goSchedule(room.id)}><CalendarDays size={17} />{t('timetable')}</button>
        <button type="button" className="button primary" onClick={() => setBooking(true)}>{t('book')}<ArrowUpRight size={17} /></button>
      </div>
    </Dialog>}
    {room && booking && <RoomBooking
      api={api} t={t} date={filters.date} rooms={catalogData?.rooms || []} space={room.id}
      suggestedSlot={room.suggestedSlot}
      close={() => setBooking(false)} onSaved={onBooked}
    />}
  </>;
}
