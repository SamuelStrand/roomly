const zone = 'Asia/Qyzylorda';

function parts(value, options) {
  return Object.fromEntries(
    new Intl.DateTimeFormat('en-GB', { timeZone: zone, ...options })
      .formatToParts(new Date(value))
      .map(({ type, value: part }) => [type, part]),
  );
}

export function campusDate(value = Date.now()) {
  const { year, month, day } = parts(value, { year: 'numeric', month: '2-digit', day: '2-digit' });
  return [year, month, day].join('-');
}

export function addDays(date, days) {
  const time = new Date(date + 'T12:00:00Z');
  time.setUTCDate(time.getUTCDate() + days);
  return time.toISOString().slice(0, 10);
}

export function campusTime(iso) {
  if (!iso) return '';
  const { hour, minute } = parts(iso, { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
  return hour + ':' + minute;
}

export function timeValue(date, time) {
  return date + 'T' + time + (time.length === 5 ? ':00' : '') + '+05:00';
}

export function inputDateTime(iso) {
  return iso ? campusDate(iso) + 'T' + campusTime(iso) : '';
}

export function dateLabel(date, language, options = { month: 'short', day: 'numeric' }) {
  const value = date.length === 10 ? date + 'T12:00:00Z' : date;
  return new Intl.DateTimeFormat(language, { timeZone: zone, ...options }).format(new Date(value));
}

export function weekday(date) {
  return (new Date(date + 'T12:00:00Z').getUTCDay() + 6) % 7;
}
