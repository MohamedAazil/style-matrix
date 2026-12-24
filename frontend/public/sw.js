/* Style Matrix service worker.
 * Registered from src/main.tsx in production builds only.
 * - App shell: precached, versioned; navigations are network-first with the cached shell as fallback.
 * - Static build assets (/assets/*): stale-while-revalidate.
 * - API calls and cross-origin requests are never cached.
 * - Web push: shows the morning outfit and other notifications, and opens the right page on click. */

const VERSION = 'v2'
const SHELL_CACHE = `sm-shell-${VERSION}`
const ASSET_CACHE = `sm-assets-${VERSION}`
const KNOWN_CACHES = [SHELL_CACHE, ASSET_CACHE]
const SHELL_URLS = ['/', '/index.html', '/manifest.webmanifest', '/icon.svg']
const MAX_ASSET_ENTRIES = 80

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(SHELL_CACHE)
      .then((cache) => cache.addAll(SHELL_URLS))
      .catch(() => undefined) // an offline install still activates; the shell fills in later
      .then(() => self.skipWaiting()),
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      const names = await caches.keys()
      await Promise.all(
        names.filter((name) => name.startsWith('sm-') && !KNOWN_CACHES.includes(name)).map((name) => caches.delete(name)),
      )
      if (self.registration.navigationPreload) {
        await self.registration.navigationPreload.enable().catch(() => undefined)
      }
      await self.clients.claim()
    })(),
  )
})

async function trimCache(name, maxEntries) {
  const cache = await caches.open(name)
  const keys = await cache.keys()
  for (let index = 0; index < keys.length - maxEntries; index++) await cache.delete(keys[index])
}

async function networkFirstNavigation(event) {
  try {
    const preloaded = await event.preloadResponse
    const response = preloaded || (await fetch(event.request))
    if (response && response.ok) {
      const copy = response.clone()
      caches.open(SHELL_CACHE).then((cache) => cache.put('/index.html', copy)).catch(() => undefined)
    }
    return response
  } catch {
    const cache = await caches.open(SHELL_CACHE)
    return (
      (await cache.match('/index.html')) ||
      (await cache.match('/')) ||
      new Response('<h1>You are offline</h1><p>Reconnect to open Style Matrix.</p>', {
        status: 503,
        headers: { 'Content-Type': 'text/html; charset=utf-8' },
      })
    )
  }
}

async function staleWhileRevalidate(event) {
  const cache = await caches.open(ASSET_CACHE)
  const cached = await cache.match(event.request)
  const network = fetch(event.request)
    .then((response) => {
      if (response && response.ok && response.type === 'basic') {
        cache.put(event.request, response.clone()).then(() => trimCache(ASSET_CACHE, MAX_ASSET_ENTRIES))
      }
      return response
    })
    .catch(() => cached)
  if (cached) {
    event.waitUntil(network.then(() => undefined))
    return cached
  }
  return network
}

async function cacheFirstShellFile(request) {
  const cache = await caches.open(SHELL_CACHE)
  const cached = await cache.match(request)
  if (cached) {
    fetch(request)
      .then((response) => response.ok && cache.put(request, response))
      .catch(() => undefined)
    return cached
  }
  return fetch(request)
}

self.addEventListener('fetch', (event) => {
  const { request } = event
  if (request.method !== 'GET') return

  const url = new URL(request.url)
  // Only this origin; never the backend, Supabase, image hosts or anything else
  if (url.origin !== self.location.origin) return
  if (url.pathname.startsWith('/api/') || url.pathname === '/api') return

  if (request.mode === 'navigate') {
    event.respondWith(networkFirstNavigation(event))
    return
  }
  if (url.pathname.startsWith('/assets/')) {
    event.respondWith(staleWhileRevalidate(event))
    return
  }
  if (url.pathname === '/manifest.webmanifest' || url.pathname === '/icon.svg') {
    event.respondWith(cacheFirstShellFile(request))
  }
})

// ---------------------------------------------------------------- push

self.addEventListener('push', (event) => {
  let payload = {}
  if (event.data) {
    try {
      payload = event.data.json()
    } catch {
      payload = { body: event.data.text() }
    }
  }
  const title = payload.title || 'Style Matrix'
  const options = {
    body: payload.body || '',
    icon: '/icon.svg',
    badge: '/icon.svg',
    tag: payload.tag || undefined,
    renotify: Boolean(payload.tag),
    data: { url: typeof payload.url === 'string' ? payload.url : '/today' },
  }
  if (payload.image) options.image = payload.image
  event.waitUntil(self.registration.showNotification(title, options))
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const target = new URL((event.notification.data && event.notification.data.url) || '/today', self.location.origin)
  // Never follow a payload to another site
  const href = target.origin === self.location.origin ? target.href : new URL('/today', self.location.origin).href

  event.waitUntil(
    (async () => {
      const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
      const existing = windows.find((client) => new URL(client.url).origin === self.location.origin)
      if (existing) {
        await existing.focus()
        if ('navigate' in existing) {
          try {
            await existing.navigate(href)
            return
          } catch {
            // Not controlled by this worker yet; fall through to a new window
          }
        } else {
          return
        }
      }
      await self.clients.openWindow(href)
    })(),
  )
})

self.addEventListener('message', (event) => {
  if (event.data === 'SKIP_WAITING') self.skipWaiting()
})
