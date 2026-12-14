export class ApiError extends Error {
  constructor(status, payload, retryAfter) {
    super('Roomly API request failed');
    this.status = status;
    this.payload = payload;
    this.retryAfter = retryAfter;
  }
}

function validationMessages(details) {
  if (typeof details === 'string') return [details];
  if (typeof details?.message === 'string') return [details.message];
  return details ? Object.values(details).flatMap(validationMessages) : [];
}

export function errorMessage(error, t) {
  if (error.status === 0) return t('offline');
  if (error.status === 429) return [t('rateLimited'), error.retryAfter && error.retryAfter + ' s'].filter(Boolean).join(' ');
  const messages = [...new Set(validationMessages(error.payload?.errors))];
  if (messages.length) return messages.join(' ');
  if (typeof error.payload?.detail === 'string') return error.payload.detail;
  return t(({ 403: 'denied', 404: 'missing' })[error.status] || 'failed');
}

export function createApi(language) {
  let csrf = '';
  let csrfRequest;

  async function transport(path, method, body, csrfToken) {
    let response;
    try {
      response = await fetch('/api/v1/' + path, {
        credentials: 'same-origin',
        method,
        headers: {
          Accept: 'application/json',
          'Accept-Language': language,
          ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
          ...(csrfToken ? { 'X-CSRFToken': csrfToken } : {}),
        },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
    } catch {
      throw new ApiError(0);
    }
    const contentType = response.headers.get('content-type') || '';
    const data = response.status !== 204 && contentType.includes('application/json')
      ? await response.json()
      : null;
    if (!response.ok) throw new ApiError(response.status, data, response.headers.get('Retry-After'));
    if (response.status !== 204 && data === null) throw new ApiError(0);
    return data;
  }

  async function request(path, method = 'GET', body) {
    const isWrite = !['GET', 'HEAD', 'OPTIONS'].includes(method);
    if (isWrite && !csrf) {
      csrfRequest ??= transport('auth/csrf/', 'GET')
        .then(result => { csrf = result.csrf_token; })
        .finally(() => { csrfRequest = undefined; });
      await csrfRequest;
    }
    try {
      const result = await transport(path, method, body, isWrite ? csrf : '');
      if (result?.csrf_token) csrf = result.csrf_token;
      if (path === 'auth/logout/' || path === 'users/me/change-password/') csrf = '';
      return result;
    } catch (error) {
      if (error.status === 403) csrf = '';
      throw error;
    }
  }

  async function list(path) {
    const first = await request(path);
    if (Array.isArray(first)) return first;
    const rows = [...(first.results || [])];
    let next = first.next;
    const visited = new Set();
    while (next) {
      const url = new URL(next, window.location.origin);
      if (!url.pathname.startsWith('/api/v1/')) break;
      const pagePath = url.pathname.slice('/api/v1/'.length) + url.search;
      if (visited.has(pagePath)) break;
      visited.add(pagePath);
      const page = await request(pagePath);
      rows.push(...page.results);
      next = page.next;
    }
    return rows;
  }

  return { request, list };
}

export function queryPath(path, fields) {
  const params = new URLSearchParams(Object.entries(fields).filter(([, value]) => value !== ''));
  return path + (params.size ? '?' + params : '');
}
