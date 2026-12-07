/* Family Task — kiosk runtime (screensaver + adhan)
 *
 * Loaded once by a CONSTANT Streamlit iframe (see app.py). Because the HTML
 * that loads this file never changes, Streamlit reuses the iframe element
 * instead of recreating it, so this script does not re-execute on reruns.
 *
 * Everything with side effects — audio, timers, DOM — lives in the PARENT
 * document realm. That is deliberate and load-bearing:
 *
 *   1. iOS will not play unmuted audio until the page has been interacted
 *      with. WebKit propagates user activation child -> ancestor only, never
 *      parent -> child. Building the Audio element on window.parent means the
 *      taps people make on Streamlit's own nav buttons unlock the adhan, with
 *      no enable-sound button anywhere.
 *   2. State on the parent survives any future iframe reload.
 *
 * Config arrives as JSON in #kiosk-config, which Python re-renders on each
 * rerun. We poll that node instead of receiving it as a script variable, which
 * is what keeps the iframe hash stable.
 */
(function () {
    'use strict';

    var win = window.parent;
    var doc = win.document;
    if (!doc) return;

    /* ── paths ──────────────────────────────────────────────────────────── */

    var pathname = win.location.pathname;
    var BASE = pathname.slice(0, pathname.lastIndexOf('/') + 1) || '/';

    /* Backgrounds and adhan files are long-lived static assets too, so they
     * carry the same content hash the runtime was itself loaded with. Without
     * it a browser replays the file set from whichever deploy it first saw. */
    /* Set on the IFRAME window by the inliner in utils/kiosk_helpers.py, just
     * before this file runs. Read it from `window` (this frame), not from `win`
     * (the parent): the runtime is inlined into the iframe, so the parent never
     * has the value and reading it there silently degrades every asset URL to an
     * unversioned one. */
    var RUNTIME_VERSION = window.KIOSK_RUNTIME_VERSION || '0';

    function asset(p) {
        return BASE + 'app/static/' + p + '?v=' + RUNTIME_VERSION;
    }

    /* ── state (on the parent, so it outlives this frame) ───────────────── */

    var K = win.__kiosk;
    if (K) {
        if (K.timer) clearTimeout(K.timer);
        if (K.sync) clearInterval(K.sync);
    }
    K = win.__kiosk = {
        timer: null,
        sync: null,
        cfg: null,
        cfgRaw: null,
        timings: null,
        timingsDay: null,
        timingsPending: false,
        pendingRetry: null,
        playing: false,
        fired: {},
        slide: null,
        foot: null,
        ssActive: false,
        ssPreview: false,
        ssEl: null,
        order: [],
        pos: 0
    };

    /* ── on-screen diagnostics ──────────────────────────────────────────────
     * A wall tablet gives you nowhere to read a console. When the Admin tab
     * asks for it, render the live runtime state straight onto the page, so a
     * silent adhan can be diagnosed from the device itself. */
    var diagEl = null;

    function dot(ok, warn) {
        var bg = ok ? '#10B981' : (warn ? '#F59E0B' : '#EF4444');
        return '<i style="display:inline-block;width:8px;height:8px;border-radius:50%;' +
               'background:' + bg + ';margin-right:8px;vertical-align:middle"></i>';
    }

    function row(label, value, ok, warn) {
        return '<div style="display:flex;justify-content:space-between;gap:18px;' +
               'padding:3px 0;border-bottom:1px solid rgba(255,255,255,0.07)">' +
               '<span style="opacity:0.75">' + label + '</span>' +
               '<span style="font-weight:600;white-space:nowrap">' +
               dot(ok, warn) + value + '</span></div>';
    }

    function hideDiagnostics() {
        if (diagEl && diagEl.parentNode) diagEl.parentNode.removeChild(diagEl);
        diagEl = null;
    }

    function renderDiagnostics() {
        var c = cfg() || {};
        if (!diagEl) {
            diagEl = doc.createElement('div');
            diagEl.className = 'kiosk-diagnostics';
            doc.body.appendChild(diagEl);
        }
        var np = nextPrayerInfo();
        var mins = np ? Math.round(np.mins / 60 * 10) / 10 : null;
        var idleMin = c.idle_timeout_ms ? Math.round(c.idle_timeout_ms / 6000) / 10 : null;
        var html = '<div style="font-weight:700;font-size:1.05em;margin-bottom:8px;' +
                   'display:flex;align-items:center;gap:8px">Kiosk runtime</div>';
        html += row('Runtime loaded', 'yes', true);
        html += row('Config parsed', c.adhan_enabled !== undefined ? 'yes' : 'no', !!c.adhan_enabled !== undefined);
        html += row('Prayer times', K.timings ? 'loaded' : 'MISSING', !!K.timings, true);
        html += row('Adhan enabled', c.adhan_enabled ? 'on' : 'off', !!c.adhan_enabled, true);
        html += row('Audio files', Object.keys(c.adhan_files || {}).length + ' / 5',
                    Object.keys(c.adhan_files || {}).length >= 5, true);
        html += row('Backgrounds', (c.backgrounds || []).length + ' images',
                    (c.backgrounds || []).length > 0, true);
        /* A picture that fails to load on the wall tablet is invisible
         * otherwise: the screensaver just shows the fallback text. */
        if (K.bgFailed) {
            html += row('Background load failures', K.bgFailed + ' so far',
                        false, true);
        }
        html += row('Screensaver', K.ssActive ? 'showing' : 'armed in ' + idleMin + ' min',
                    K.ssActive || !!K.idle, true);
        html += row('Next adhan', np ? np.name + ' ' + np.label + ' · in ' + mins + 'h' : 'unknown',
                    !!np, true);
        html += row('Sound unlocked', K.unlocked ? 'yes' : 'NO — tap the screen',
                    !!K.unlocked);
        html += row('Pending retry', K.pendingRetry || 'none', !K.pendingRetry, true);
        html += row('Wake lock', K.wake ? 'held' : 'not held', !!K.wake, true);
        diagEl.innerHTML = html;
    }

    /* ── Admin status strip ──────────────────────────────────────────────────
     * A tablet on a wall has nowhere to read a console, and a test control
     * that silently does nothing is indistinguishable from a broken one. The
     * Kiosk tab renders three chips; the runtime fills them on every tick so
     * the real state is readable on the device itself. */
    function setStatus(part, text, tone) {
        var host = doc.getElementById('kiosk-status');
        if (!host) return;
        var el = host.querySelector('[data-part="' + part + '"]');
        if (!el) return;
        if (el.textContent !== text) el.textContent = text;
        if (tone) el.setAttribute('data-tone', tone);
        else el.removeAttribute('data-tone');
    }

    function renderStatus() {
        var c = cfg() || {};
        var bgs = (c.backgrounds || []).length;
        var files = Object.keys(c.adhan_files || {}).length;
        var state = K.ssActive
            ? (K.ssPreview ? 'preview showing' : 'showing')
            : (K.idle ? 'armed' : 'timer off');
        setStatus('runtime', 'Runtime ready', 'ok');
        setStatus('assets', bgs + ' backgrounds · ' + files + '/5 adhan',
            (bgs > 0 && files >= 5) ? 'ok' : 'warn');
        setStatus('state', 'Screensaver ' + state, K.ssActive ? 'ok' : null);
        /* Stated on the page on purpose. It is the content hash of this file, so
         * a tablet running an older deploy can be told apart from a current one
         * without a console. */
        setStatus('version', 'runtime ' + RUNTIME_VERSION, null);
    }

    /* ── config ─────────────────────────────────────────────────────────── */

    function readConfig() {
        var el = doc.getElementById('kiosk-config');
        var raw = el ? (el.textContent || '').trim() : '';
        if (!raw) return null;
        if (raw === K.cfgRaw) return K.cfg;
        try {
            K.cfgRaw = raw;
            K.cfg = JSON.parse(raw);
        } catch (e) {
            console.error('[kiosk] bad config JSON', e);
            K.cfg = null;
        }
        return K.cfg;
    }

    function cfg() {
        return K.cfg || readConfig();
    }

    /* ── small helpers ──────────────────────────────────────────────────── */

    function pad(n) { return n < 10 ? '0' + n : '' + n; }

    function todayKey(d) {
        d = d || new Date();
        return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
    }

    function apiDate(d) {
        d = d || new Date();
        return pad(d.getDate()) + '-' + pad(d.getMonth() + 1) + '-' + d.getFullYear();
    }

    function hijriDate(d) {
        d = d || new Date();
        var months = [
            'Muharrem', 'Safer', 'Rebîülevvel', 'Rebîülahir',
            'Cemâziyelevvel', 'Cemâziyelahir', 'Recep', 'Şaban',
            'Ramazan', 'Şevval', 'Zilkade', 'Zilhicce'
        ];
        var tries = [
            { locale: 'en-u-ca-islamic-umalqura-nu-latn', opts: { day: 'numeric', month: 'numeric', year: 'numeric' } },
            { locale: 'en-GB', opts: { day: 'numeric', month: 'numeric', year: 'numeric', calendar: 'islamic-umalqura', numberingSystem: 'latn' } },
            { locale: 'en-u-ca-islamic-nu-latn', opts: { day: 'numeric', month: 'numeric', year: 'numeric' } },
            { locale: 'en-GB', opts: { day: 'numeric', month: 'numeric', year: 'numeric', calendar: 'islamic', numberingSystem: 'latn' } }
        ];
        for (var i = 0; i < tries.length; i++) {
            try {
                var fmt = new Intl.DateTimeFormat(tries[i].locale, tries[i].opts);
                var parts = typeof fmt.formatToParts === 'function' ? fmt.formatToParts(d) : null;
                var day = 0, month = 0, year = 0;
                if (parts) {
                    for (var j = 0; j < parts.length; j++) {
                        if (parts[j].type === 'day') day = parseInt(parts[j].value, 10);
                        else if (parts[j].type === 'month') month = parseInt(parts[j].value, 10);
                        else if (parts[j].type === 'year') year = parseInt(parts[j].value, 10);
                    }
                } else {
                    var out = fmt.format(d);
                    var nums = String(out).match(/\d+/g);
                    if (nums && nums.length >= 3) {
                        day = parseInt(nums[0], 10);
                        month = parseInt(nums[1], 10);
                        year = parseInt(nums[2], 10);
                    }
                }
                if (year >= 1300 && year <= 1600 && month >= 1 && month <= 12 && day >= 1 && day <= 30) {
                    return day + ' ' + months[month - 1] + ' ' + year;
                }
            } catch (e) { /* try next */ }
        }
        return '';
    }

    /* ── toast ──────────────────────────────────────────────────────────── */

    var toastEl = null;
    function toast(text, cls) {
        if (toastEl && toastEl.parentNode) toastEl.parentNode.removeChild(toastEl);
        var el = doc.createElement('div');
        el.className = 'kiosk-audio-status ' + (cls || 'ok');
        el.textContent = text;
        doc.body.appendChild(el);
        toastEl = el;
        setTimeout(function () {
            if (toastEl === el && el.parentNode) el.parentNode.removeChild(el);
            if (toastEl === el) toastEl = null;
        }, 6000);
    }

    /* ══════════════════════════════════════════════════════════════════════
     * ADHAN
     * ══════════════════════════════════════════════════════════════════════ */

    var PRAYERS = ['Fajr', 'Dhuhr', 'Asr', 'Maghrib', 'Isha'];
    var GRACE_MS = 5 * 60 * 1000;   /* still play if we opened/returned late */
    var LOOKAHEAD_MS = 12 * 60 * 60 * 1000;

    /* Prayer times come straight from the browser. Both providers send
     * Access-Control-Allow-Origin: *, so there is no need to route them
     * through Python — which also means the adhan keeps working when the
     * Streamlit server has cold-cache timings. */
    function fetchTimings(force) {
        var c = cfg();
        if (!c) return;
        var day = todayKey();
        if (!force && K.timings && K.timingsDay === day) return;
        if (K.timingsPending) return;

        K.timingsPending = true;
        var lat = c.lat, lon = c.lon;
        var qs = 'latitude=' + encodeURIComponent(lat) +
                 '&longitude=' + encodeURIComponent(lon) +
                 '&method=' + encodeURIComponent(c.method) +
                 '&school=' + encodeURIComponent(c.school);

        fetch('https://api.aladhan.com/v1/timings/' + apiDate() + '?' + qs, { mode: 'cors' })
            .then(function (r) { return r.ok ? r.json() : Promise.reject(r.status); })
            .then(function (j) { applyTimings(j && j.data && j.data.timings); })
            .catch(function () {
                var qs2 = 'city=Cambridge&country=United%20Kingdom&method=' +
                          encodeURIComponent(c.method) + '&school=' + encodeURIComponent(c.school);
                return fetch('https://api.islamic.app/v1/timings/today?' + qs2, { mode: 'cors' })
                    .then(function (r) { return r.ok ? r.json() : Promise.reject(r.status); })
                    .then(function (j) { applyTimings(j && j.timings); })
                    .catch(function (e) {
                        console.warn('[kiosk] prayer times unavailable', e);
                    });
            })
            .then(function () { K.timingsPending = false; });
    }

    function applyTimings(t) {
        if (!t) return;
        K.timings = t;
        K.timingsDay = todayKey();
        cacheTimings(t);
        arm();
    }

    function cacheTimings(t) {
        try {
            win.localStorage.setItem('adhan.timings.' + K.timingsDay, JSON.stringify(t));
        } catch (e) { /* private mode / quota */ }
    }

    function readCachedTimings() {
        try {
            var raw = win.localStorage.getItem('adhan.timings.' + todayKey());
            if (raw) {
                K.timings = JSON.parse(raw);
                K.timingsDay = todayKey();
                return true;
            }
        } catch (e) { /* ignore */ }
        return false;
    }

    /* Cambridge Central Mosque convention: adhan for Fajr goes at sunrise
     * minus a lead time, not at the reported Fajr time. */
    function effectiveTime(name) {
        var t = K.timings;
        if (!t) return null;
        var raw = t[name];
        if (name === 'Fajr' && t.Sunrise) {
            var p = t.Sunrise.split(':');
            var mins = parseInt(p[0], 10) * 60 + parseInt(p[1], 10) + (cfg().fajr_offset_min || 0);
            if (!isNaN(mins)) {
                var h = Math.floor(mins / 60), m = mins % 60;
                if (h < 0) h += 24;
                return pad(h) + ':' + pad(m);
            }
        }
        return raw || null;
    }

    /* Today's schedule as absolute timestamps. */
    function schedule() {
        var out = [];
        for (var i = 0; i < PRAYERS.length; i++) {
            var time = effectiveTime(PRAYERS[i]);
            if (!time) continue;
            var p = time.split(':');
            var h = parseInt(p[0], 10), m = parseInt(p[1], 10);
            if (isNaN(h) || isNaN(m)) continue;
            var d = new Date();
            d.setHours(h, m, 0, 0);
            out.push({ name: PRAYERS[i], label: time, at: d });
        }
        out.sort(function (a, b) { return a.at - b.at; });
        return out;
    }

    /* ── dedup (localStorage: survives reruns AND full page reloads) ────── */

    function playedKey() { return 'adhan.played.' + todayKey(); }

    function loadPlayed() {
        try {
            var raw = win.localStorage.getItem(playedKey());
            var arr = raw ? JSON.parse(raw) : [];
            K.fired = {};
            for (var i = 0; i < arr.length; i++) K.fired[arr[i]] = true;
        } catch (e) { K.fired = {}; }
    }

    function markPlayed(name) {
        K.fired[name] = true;
        try {
            win.localStorage.setItem(playedKey(), JSON.stringify(Object.keys(K.fired)));
        } catch (e) { /* ignore */ }
    }

    /* Drop stale adhan keys, but keep the last few days of both the played
     * markers and the timings cache — pruning the timings here would leave
     * readCachedTimings() with nothing to show on a cold start. */
    function pruneCache() {
        try {
            var keep = {}, i, k, d, day;
            for (i = 0; i < 4; i++) {
                d = new Date(Date.now() - i * 864e5);
                day = d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
                keep['adhan.played.' + day] = 1;
                keep['adhan.timings.' + day] = 1;
            }
            for (i = win.localStorage.length - 1; i >= 0; i--) {
                k = win.localStorage.key(i);
                if (k && k.indexOf('adhan.') === 0 && !keep[k]) win.localStorage.removeItem(k);
            }
        } catch (e) { /* ignore */ }
    }

    /* ── audio ──────────────────────────────────────────────────────────── */

    /* Built in the parent realm: see the file header. */
    function audio() {
        if (!K.el) {
            K.el = new win.Audio();
            K.el.preload = 'auto';
        }
        return K;
    }

    function audioUrl(name) {
        var c = cfg();
        var files = (c && c.adhan_files) || {};
        var f = files[name.toLowerCase()];
        if (!f) return null;
        return asset('adhan/' + encodeURIComponent(f));
    }

    /* A 50 ms silent WAV, built in JS. Used to prime the parent's media
     * session from inside a real gesture — inaudible, and no base64 blob in
     * the Python source. */
    function silentUrl() {
        if (K.silent) return K.silent;
        var sr = 8000, n = Math.floor(sr * 0.05);
        var buf = new win.ArrayBuffer(44 + n * 2);
        var dv = new win.DataView(buf);
        var str = function (o, s) { for (var i = 0; i < s.length; i++) dv.setUint8(o + i, s.charCodeAt(i)); };
        str(0, 'RIFF');
        dv.setUint32(4, 36 + n * 2, true);
        str(8, 'WAVEfmt ');
        dv.setUint32(16, 16, true);
        dv.setUint16(20, 1, true);
        dv.setUint16(22, 1, true);
        dv.setUint32(24, sr, true);
        dv.setUint32(28, sr * 2, true);
        dv.setUint16(32, 2, true);
        dv.setUint16(34, 16, true);
        str(36, 'data');
        dv.setUint32(40, n * 2, true);
        var blob = new win.Blob([buf], { type: 'audio/wav' });
        K.silent = win.URL.createObjectURL(blob);
        return K.silent;
    }

    /* ── audio unlock hint ──────────────────────────────────────────────────
     * iOS refuses unmuted playback until the page has been interacted with.
     * The adhan then sits in pendingRetry waiting for a gesture that, on a
     * wall-mounted tablet, may never come. A 6-second toast is not enough: it
     * expires long before anyone notices. This stays on screen, centred at the
     * bottom, until a gesture actually unlocks the session. */
    var unlockEl = null;

    function unlockHint(on, text) {
        if (!on) {
            if (unlockEl && unlockEl.parentNode) unlockEl.parentNode.removeChild(unlockEl);
            unlockEl = null;
            return;
        }
        if (unlockEl && unlockEl.parentNode) {
            if (unlockEl.textContent !== text) unlockEl.textContent = text;
            return;
        }
        unlockEl = doc.createElement('div');
        unlockEl.className = 'kiosk-unlock-hint';
        unlockEl.textContent = text;
        doc.body.appendChild(unlockEl);
    }

    function prime() {
        /* Never prime over a live adhan. The test buttons are dispatched from a
         * capture-phase listener, so prime() runs immediately after
         * playAdhan() on the very same tap; without this it would pause the
         * element and drop its source 90ms later, which looks exactly like a
         * button that does nothing. */
        if (K.playing) return;
        var a = audio();
        try {
            a.el.pause();
            a.el.src = silentUrl();
            a.el.volume = 0;
            var p = a.el.play();
            if (p && p.then) {
                p.then(function () {
                    setTimeout(function () {
                        try { a.el.pause(); } catch (e) {}
                        a.el.volume = 1;
                        a.el.removeAttribute('src');
                    }, 90);
                    /* The silent clip played, so the parent's media session is
                     * unlocked and later timer-driven playback will be allowed. */
                    K.unlocked = true;
                    unlockHint(false);
                }).catch(function () {});
            }
        } catch (e) { /* ignore */ }
    }

    function playAdhan(name, isTest) {
        var a = audio();
        var url = audioUrl(name);
        if (!url) {
            toast('No audio file for ' + name, 'err');
            return;
        }
        try {
            a.el.src = url;
            a.el.currentTime = 0;
            a.el.volume = 1;
        } catch (e) {
            toast('Adhan audio error', 'err');
            return;
        }
        /* Latched synchronously, not in the play() promise: prime() runs later
         * on the same tap and has to see the adhan as already live. */
        K.playing = true;
        var p = a.el.play();
        if (p && p.then) {
            p.then(function () {
                /* A test must not consume the real adhan for that prayer. */
                if (!isTest) markPlayed(name);
                K.pendingRetry = null;
                K.unlocked = true;
                a.el.onended = a.el.onerror = function () { K.playing = false; };
                unlockHint(false);
                toast(name + (isTest ? ' adhan (test)' : ' adhan'), 'ok');
            }).catch(function () {
                /* Autoplay refused. Do not latch a false "unlocked" flag —
                 * keep the request and retry on the next real gesture. */
                try { a.el.pause(); } catch (e) {}
                K.playing = false;
                K.pendingRetry = name;
                K.unlocked = false;
                toast('Autoplay blocked', 'warn');
                unlockHint(true, 'Tap anywhere once to let the adhan sound');
            });
        } else if (!isTest) {
            markPlayed(name);
        }
    }

    /* ── the scheduler ──────────────────────────────────────────────────── */

    function arm() {
        if (K.timer) { clearTimeout(K.timer); K.timer = null; }
        var c = cfg();
        if (!c || !c.adhan_enabled) return;
        /* A wall tablet can stay focused across midnight. Refresh the date
         * before trying to schedule yesterday's timings. */
        if (K.timingsDay && K.timingsDay !== todayKey()) {
            K.fired = {};
            fetchTimings(true);
            return;
        }
        if (!K.timings) { fetchTimings(); return; }

        var list = schedule();
        if (!list.length) return;
        var now = Date.now();
        var soonest = null;

        for (var i = 0; i < list.length; i++) {
            var t = list[i].at.getTime();
            var delta = t - now;
            if (delta <= 0 && delta > -GRACE_MS && !K.fired[list[i].name]) {
                playAdhan(list[i].name);
                /* Re-check at the edge of the grace window, so a tab that was
                 * suspended mid-window still gets it exactly once. */
                K.timer = setTimeout(arm, GRACE_MS + 1000);
                return;
            }
            if (delta > 0 && delta < LOOKAHEAD_MS) {
                if (soonest === null || delta < soonest) soonest = delta;
            }
        }

        if (soonest !== null) {
            K.timer = setTimeout(arm, soonest);
        } else {
            /* There are no more prayers today. Wake at the next local
             * midnight so Fajr is not lost when the screen stays on all night. */
            var next = new Date();
            next.setHours(24, 0, 1, 0);
            K.timer = setTimeout(function () {
                K.fired = {};
                fetchTimings(true);
                arm();
            }, Math.max(1000, next.getTime() - Date.now()));
        }
    }

    /* ── wake lock ──────────────────────────────────────────────────────── */

    function wakeLock() {
        if (K.wake || !win.navigator || !('wakeLock' in win.navigator)) return;
        if (doc.visibilityState !== 'visible') return;
        win.navigator.wakeLock.request('screen').then(function (wl) {
            K.wake = wl;
            wl.addEventListener('release', function () { K.wake = null; });
        }).catch(function (e) {
            /* Low battery / power saving — not fatal, and not worth a banner. */
            K.wake = null;
        });
    }

    /* ══════════════════════════════════════════════════════════════════════
     * SCREENSAVER
     * ══════════════════════════════════════════════════════════════════════ */

    function shuffle(n) {
        var a = [], i, j, t;
        for (i = 0; i < n; i++) a.push(i);
        for (i = n - 1; i > 0; i--) {
            j = Math.floor(Math.random() * (i + 1));
            t = a[i]; a[i] = a[j]; a[j] = t;
        }
        return a;
    }

    /* Walks a shuffled order, reshuffling each time it runs out.

     * K.pos starts at -1 so the first call lands on order[0] by incrementing
     * like every other call. It used to start at 0 with a special case in
     * paintImage() for "the first image", and that special case never advanced
     * the counter -- so the screensaver showed the same picture for its entire
     * life and only ever looked random on the very first load. */
    function nextIndex() {
        K.pos++;
        if (K.pos >= K.order.length) {
            var previous = K.order[K.order.length - 1];
            K.order = shuffle(K.order.length);
            /* A fresh shuffle can legally put the image we just showed first
             * again, which reads as "it is stuck" on a wall display. Swap it
             * out rather than repeating a picture back to back. */
            if (K.order[0] === previous && K.order.length > 1) {
                var j = 1 + Math.floor(Math.random() * (K.order.length - 1));
                var t = K.order[0]; K.order[0] = K.order[j]; K.order[j] = t;
            }
            K.pos = 0;
        }
        return K.order[K.pos];
    }

    function bgUrls() {
        var c = cfg();
        var names = (c && c.backgrounds) || [];
        var out = [];
        for (var i = 0; i < names.length; i++) {
            var value = names[i];
            if (!value) continue;
            /* Newer config sends ready-to-use sources (data URLs). Older config
             * may still send bare filenames, so keep the static path fallback. */
            if (/^(data:|https?:|blob:)/.test(value)) out.push(value);
            else out.push(asset('backgrounds/' + encodeURIComponent(value)));
        }
        return out;
    }

    function showScreensaver(opts) {
        if (K.ssActive) return;
        var preview = !!(opts && opts.preview);
        K.ssPreview = preview;
        /* The idle screensaver belongs to a wall display nobody is meant to
         * touch, so it dismisses itself on the first sign of life. That is
         * correct there and exactly wrong for the Admin test: the pointer is
         * live and Streamlit fires scroll/resize while the page settles, so a
         * preview used to survive about a second and vanish — which read as
         * "the button does nothing". A preview ignores activity entirely and
         * waits for a deliberate tap. */
        K.ignoreActivityUntil = Date.now() + (preview ? 60000 : 1500);
        var imgs = bgUrls();
        K.ssActive = true;
        doc.documentElement.classList.add('kiosk-active');

        var el = doc.createElement('div');
        el.className = 'kiosk-screensaver' + (preview ? ' kiosk-screensaver--preview' : '');

        var box = doc.createElement('div');
        box.className = 'kiosk-screensaver-images';
        el.appendChild(box);

        var foot = doc.createElement('div');
        foot.className = 'kiosk-screensaver-footer';
        el.appendChild(foot);

        doc.body.appendChild(el);
        K.ssEl = el;

        K.order = shuffle(imgs.length);
        K.pos = -1;
        if (imgs.length) {
            /* The slideshow starts either way. A failed first picture must not
             * leave the screensaver frozen on whatever the fallback says, so
             * the chain continues on the short retry delay instead. */
            showPicture(imgs, nextIndex(), function (ok) {
                if (imgs.length > 1) scheduleSlide(imgs, nextDelay(ok));
            });
        } else {
            box.classList.add('kiosk-screensaver-images--fallback');
            box.textContent = 'Kiosk mode active';
        }

        renderFooter();
        K.foot = setInterval(renderFooter, 30000);

        var dismiss = function () { hideScreensaver(); };
        el.addEventListener('click', dismiss);
        el.addEventListener('touchend', dismiss);
    }

    /* How long one picture gets to arrive before it is written off. A request
     * that never settles would otherwise hang the slideshow forever with no
     * error event at all. */
    var IMG_LOAD_TIMEOUT = 12000;
    var SLIDE_MS = 10000;
    /* How fast to move on after a failure, rather than sitting out the whole
     * slide duration waiting for a picture that is never going to arrive. */
    var RETRY_MS = 1500;
    /* While nothing has ever displayed there is no picture to look at, so the
     * screensaver scans the set quickly instead of at slideshow pace. */
    var SCAN_MS = 250;
    /* Consecutive failures with nothing shown before the screensaver admits
     * the display is not working. Set well below the number of backgrounds,
     * because a blank wall is worse than a caption -- but also well above a
     * single bad file, which must never stop the slideshow on its own. */
    var SCAN_GIVE_UP = 12;

    /* A successful picture is held for the full slide. A failure is retried
     * briskly, and briskly again while there is still nothing on screen, so a
     * display that cannot load anything reaches the caption in seconds rather
     * than minutes. */
    function nextDelay(ok) {
        if (ok) return SLIDE_MS;
        return K.bgShown ? RETRY_MS : SCAN_MS;
    }

    /* The single timer that drives the slideshow.

     * There used to be two: a 10s interval and a separate recursive retry
     * chain. They raced, and the loser cleared the box -- so when every image
     * was failing, the "Kiosk mode active" caption appeared and was wiped 10
     * seconds later, leaving the wall display blank. One timer, one job. */
    function scheduleSlide(imgs, delay) {
        if (!K.ssEl) return;
        if (K.slide) { clearTimeout(K.slide); K.slide = null; }
        K.slide = setTimeout(function () {
            K.slide = null;
            if (!K.ssEl) return;
            showPicture(imgs, nextIndex(), function (ok) {
                /* The next slide is scheduled from the load settling, not from
                 * a fixed tick, so a slow connection never has two
                 * multi-megabyte downloads in flight at once. */
                scheduleSlide(imgs, nextDelay(ok));
            });
        }, delay);
    }

    /* Shows one picture, and only swaps it in once it has actually decoded.
     *
     * The old code emptied the box and then started loading, so any slow or
     * failed image left a blank frame; on a wall display a caption about the
     * screensaver is a worse answer than the previous picture, which was
     * perfectly good. Now the outgoing picture stays up until its replacement
     * is decoded, a failure just tries the next one, and the caption is
     * reserved for the case where nothing has ever displayed. */
    function showPicture(imgs, idx, done) {
        var box = K.ssEl && K.ssEl.querySelector('.kiosk-screensaver-images');
        if (!box || !imgs.length) { done(false); return; }

        var img = doc.createElement('img');
        img.alt = '';
        img.className = 'kiosk-screensaver-img';
        var settled = false;

        function failed() {
            if (settled) return;
            settled = true;
            clearTimeout(timer);
            K.bgFailed = (K.bgFailed || 0) + 1;
            /* Counted as a streak, not as a depth. The retry is no longer
             * recursive, so a per-attempt counter would always read zero and
             * the caption below could never be reached. */
            K.bgStreak = (K.bgStreak || 0) + 1;
            /* Nothing has ever displayed, so there is no earlier picture to
             * fall back on and a caption is the honest thing to put on the
             * wall. Bounded rather than waiting for a full pass of the set:
             * with a 12s timeout per picture, exhausting 39 of them would
             * leave the display blank for over eight minutes. */
            if (!K.bgShown && K.bgStreak >= SCAN_GIVE_UP) {
                box.classList.add('kiosk-screensaver-images--fallback');
                box.setAttribute('aria-label', 'Kiosk screensaver active');
                box.textContent = 'Kiosk mode active';
            }
            done(false);
        }

        var timer = setTimeout(failed, IMG_LOAD_TIMEOUT);
        img.addEventListener('load', function () {
            if (settled) return;
            settled = true;
            clearTimeout(timer);
            /* The swap happens here, at the last moment, so the screen is
             * never showing an empty box. */
            while (box.firstChild) box.removeChild(box.firstChild);
            box.classList.remove('kiosk-screensaver-images--fallback');
            box.removeAttribute('aria-label');
            img.classList.add('active');
            box.appendChild(img);
            K.bgShown = (K.bgShown || 0) + 1;
            K.bgStreak = 0;
            done(true);
        });
        img.addEventListener('error', failed);
        img.src = imgs[idx];
    }

    function nextPrayerInfo() {
        if (!K.timings) return null;
        var list = schedule();
        var nowMin = new Date().getHours() * 60 + new Date().getMinutes();
        var best = Infinity, found = null;
        for (var i = 0; i < list.length; i++) {
            var p = list[i].label.split(':');
            var m = parseInt(p[0], 10) * 60 + parseInt(p[1], 10);
            var diff = m - nowMin;
            if (diff <= 0) diff += 1440;
            if (diff < best) { best = diff; found = list[i]; }
        }
        return found ? { name: found.name, label: found.label, mins: best } : null;
    }

    function tickerText() {
        var now = new Date();
        var parts = [];
        parts.push(now.toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'long', year: 'numeric' }) +
            ' · ' + pad(now.getHours()) + ':' + pad(now.getMinutes()));
        var hijri = hijriDate(now);
        if (hijri) parts.push('Hicri: ' + hijri.replace(/^Hicr[îi]\s*:?\s*/i, ''));

        var c = cfg();
        if (c && c.weather) {
            var weather = c.weather.icon + ' ' + c.weather.temp + c.weather.unit;
            if (c.weather.condition) weather += ' ' + c.weather.condition;
            if (c.weather.city) weather += ', ' + c.weather.city;
            parts.push(weather);
        }

        var np = nextPrayerInfo();
        if (np) {
            var left = np.mins >= 60
                ? Math.floor(np.mins / 60) + 'h' + (np.mins % 60 ? ' ' + pad(np.mins % 60) + 'm' : '')
                : np.mins + ' min';
            parts.push('Next prayer: ' + np.name + ' ' + np.label + ' (in ' + left + ')');
        }
        return parts.join('   •   ');
    }

    function renderFooter() {
        if (!K.ssEl) return;
        var foot = K.ssEl.querySelector('.kiosk-screensaver-footer');
        if (!foot) return;
        var message = tickerText();
        var html = '';
        if (K.ssPreview) {
            html += '<span class="kiosk-ss-preview">Preview · tap anywhere to exit</span>';
        }
        html += '<div class="kiosk-ss-ticker" aria-label="Screensaver information ticker">' +
            '<div class="kiosk-ss-ticker__track">' +
            '<span class="kiosk-ss-ticker__item">' + message + '</span>' +
            '<span class="kiosk-ss-ticker__item" aria-hidden="true">' + message + '</span>' +
            '</div></div>';
        foot.innerHTML = html;
    }

    function hideScreensaver() {
        if (!K.ssActive) return;
        K.ssActive = false;
        K.ssPreview = false;
        doc.documentElement.classList.remove('kiosk-active');
        /* clearTimeout, not clearInterval: the slideshow is a chained timeout,
         * so this is what actually stops the next picture being requested. */
        if (K.slide) { clearTimeout(K.slide); K.slide = null; }
        if (K.foot) { clearInterval(K.foot); K.foot = null; }
        if (K.ssEl && K.ssEl.parentNode) K.ssEl.parentNode.removeChild(K.ssEl);
        K.ssEl = null;
        K.order = [];
        K.pos = 0;
        idle();
    }

    /* ── idle / screensaver timer ───────────────────────────────────────── */

    function idle() {
        if (K.idle) { clearTimeout(K.idle); K.idle = null; }
        var c = cfg();
        if (!c || !c.screensaver_enabled) return;
        if (!bgUrls().length) return;
        K.idle = setTimeout(showScreensaver, c.idle_timeout_ms || 300000);
    }

    function activity() {
        /* A preview is not an idle screensaver, so it must not treat the
         * pointer the tester is still moving as a request to leave. Only the
         * overlay's own tap handler dismisses it. */
        if (K.ssPreview) return;
        if (K.ignoreActivityUntil && Date.now() < K.ignoreActivityUntil) return;
        if (K.ssActive) hideScreensaver();
        idle();
    }

    /* One tap produces pointerdown and then click. Without this guard the
     * adhan is started twice, and the second call reassigns src while the
     * first load is still in flight — the element aborts and reports the
     * failure as a blocked autoplay, which is a misleading thing to show. */
    var lastAction = { key: '', at: 0 };

    function handleKioskControl(event) {
        var target = event.target && event.target.closest
            ? event.target.closest('[data-kiosk-action]') : null;
        if (!target) return;
        var action = target.getAttribute('data-kiosk-action');
        var key = action + ':' + (target.getAttribute('data-kiosk-prayer') || '');
        var now = Date.now();
        if (key === lastAction.key && now - lastAction.at < 700) return;
        lastAction.key = key;
        lastAction.at = now;

        if (action === 'preview' || action === 'screensaver') showScreensaver({ preview: true });
        if (action === 'adhan') playAdhan(target.getAttribute('data-kiosk-prayer') || 'Fajr', true);
        renderStatus();
    }

    /* ══════════════════════════════════════════════════════════════════════
     * WIRING
     * ══════════════════════════════════════════════════════════════════════ */

    var GESTURES = ['pointerdown', 'touchstart', 'mousedown', 'keydown', 'click'];

    function onGesture() {
        audio();                       /* build the element on first touch */
        prime();
        if (K.pendingRetry) {
            var name = K.pendingRetry;
            K.pendingRetry = null;
            playAdhan(name);
        }
    }

    GESTURES.forEach(function (evt) {
        doc.addEventListener(evt, onGesture, { passive: true });
    });
    /* The controls are mounted by Streamlit after this runtime. Capture the
     * click at the parent window so the test remains a real browser gesture. */
    win.addEventListener('pointerdown', handleKioskControl, true);
    win.addEventListener('click', handleKioskControl, true);

    var IDLE_EVENTS = ['mousemove', 'wheel', 'scroll', 'touchstart', 'click'];
    IDLE_EVENTS.forEach(function (evt) {
        doc.addEventListener(evt, activity, { passive: true });
    });

    doc.addEventListener('visibilitychange', function () {
        if (doc.visibilityState === 'visible') {
            wakeLock();
            fetchTimings();
            arm();
            idle();
        }
    });

    win.addEventListener('focus', function () { fetchTimings(); arm(); });
    win.addEventListener('pageshow', function () { fetchTimings(true); arm(); });
    win.addEventListener('focus', renderStatus);

    /* Config can change under us (admin toggles, test buttons). Re-arm when
     * it does. Polling a tiny text node is far cheaper than the old design,
     * which rebuilt a multi-megabyte iframe every time the data changed.
     *
     * idle() MUST be re-armed here too. It used to run only at startup, so if
     * the first script pass happened before Streamlit had mounted
     * #kiosk-config, cfg() was null, no timer was ever created, and nothing
     * later re-armed it: on a tablet nobody touches, the screensaver could
     * then never appear at all. */
    /* The Admin test buttons update #kiosk-config after a Streamlit rerun. A
     * four-second poll makes a working test look broken, especially when the
     * page settles or the tablet is being checked by hand. This is a tiny local
     * DOM read, so keep the handoff responsive without touching any API. */
    K.sync = setInterval(function () {
        var c = readConfig();
        if (!c) return;
        var sig = JSON.stringify([
            c.adhan_enabled, c.screensaver_enabled, c.idle_timeout_ms,
            c.trigger_adhan, c.trigger_screensaver, c.fajr_offset_min,
            c.diagnostics,
            c.adhan_files, c.backgrounds && c.backgrounds.length
        ]);
        if (sig !== K.sig) {
            K.sig = sig;
            arm();
            idle();
            if (c.trigger_screensaver) showScreensaver({ preview: true });
        }
        if (K.timingsDay && K.timingsDay !== todayKey()) {
            K.fired = {};
            fetchTimings(true);
        }
        if (c.diagnostics) renderDiagnostics();
        else if (diagEl) hideDiagnostics();
        if (c.trigger_adhan) {
            if (K.triggered !== c.trigger_adhan) {
                K.triggered = c.trigger_adhan;
                playAdhan(c.trigger_adhan, true);
            }
        } else {
            /* Cleared server-side once delivered, so allow the same prayer to
             * be tested again. */
            K.triggered = null;
        }
        /* Only nag when an adhan is genuinely stuck, which is the one case a
         * tap can actually fix. This used to fire whenever audio was merely
         * locked, and the runtime is mounted on every page, so the Board
         * carried a permanent "Tap anywhere once to enable the adhan" banner
         * over the family task list. playAdhan() already raises the hint at
         * the moment autoplay is refused, so a blocked adhan is still
         * reported -- with a reason -- while an idle kiosk stays quiet. */
        if (K.unlocked && K.pendingRetry) unlockHint(false);
        renderStatus();
    }, 500);

    /* ── init ───────────────────────────────────────────────────────────── */

    pruneCache();
    loadPlayed();
    readConfig();
    if (!readCachedTimings()) fetchTimings();
    wakeLock();
    idle();
    arm();

    /* Console handle for manual checks, mirrored by the Admin → Kiosk
     * diagnostics panel so the real state is readable on the device itself
     * instead of having to be guessed at. */
    win.Adhan = {
        play: function (n) { playAdhan(n || 'fajr'); },
        state: function () {
            var list = schedule();
            var now = Date.now();
            var next = null;
            for (var i = 0; i < list.length; i++) {
                var d = list[i].at.getTime() - now;
                if (d > 0 && (next === null || d < next.in)) {
                    next = { name: list[i].name, at: list[i].label, in: d };
                }
            }
            return {
                runtimeLoaded: true,
                configParsed: !!K.cfg,
                screensaverEnabled: !!(K.cfg && K.cfg.screensaver_enabled),
                adhanEnabled: !!(K.cfg && K.cfg.adhan_enabled),
                backgrounds: (K.cfg && K.cfg.backgrounds || []).length,
                adhanFiles: Object.keys((K.cfg && K.cfg.adhan_files) || {}).length,
                idleArmed: !!K.idle,
                idleTimeoutMs: K.cfg ? K.cfg.idle_timeout_ms : null,
                adhanArmed: !!K.timer,
                timingsLoaded: !!K.timings,
                timingsDay: K.timingsDay,
                nextPrayer: next,
                audioUnlocked: !!K.unlocked,
                pendingRetry: K.pendingRetry,
                firedToday: Object.keys(K.fired),
                wakeLock: !!K.wake,
                screensaverActive: K.ssActive,
                audio: audioUrl('fajr')
            };
        }
    };
    win.Kiosk = {
        screensaver: showScreensaver,
        preview: function () { showScreensaver({ preview: true }); },
        dismiss: hideScreensaver,
        playAdhan: function (name) { playAdhan(name || 'Fajr', true); }
    };
})();
