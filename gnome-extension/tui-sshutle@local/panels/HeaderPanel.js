/**
 * HeaderPanel — Cabecera: título, badge, daemon start/stop, disconnect all.
 */

import St from 'gi://St';
import Clutter from 'gi://Clutter';

import { STATUS_META } from '../apiClient.js';

export function statusBadgeClass(kind) {
    switch (kind) {
    case 'ok':
        return 'tss-badge tss-badge-ok';
    case 'warn':
        return 'tss-badge tss-badge-warn';
    case 'bad':
        return 'tss-badge tss-badge-bad';
    default:
        return 'tss-badge tss-badge-muted';
    }
}

/**
 * @param {import('../apiClient.js').ApiClient} _client
 */
export function createHeader(_client) {
    const root = new St.BoxLayout({
        vertical: true,
        style_class: 'tss-header',
        x_expand: true,
    });

    const top = new St.BoxLayout({
        style_class: 'tss-header-top',
        x_expand: true,
    });

    const titles = new St.BoxLayout({
        vertical: true,
        style_class: 'tss-header-titles',
        x_expand: true,
    });
    const title = new St.Label({ text: 'TUI Sshuttle', style_class: 'tss-title' });
    const subtitle = new St.Label({
        text: 'daemon · sshuttle / reverse',
        style_class: 'tss-subtitle',
    });
    titles.add_child(title);
    titles.add_child(subtitle);

    const summary = new St.Label({
        text: '—',
        style_class: statusBadgeClass('muted'),
        y_align: Clutter.ActorAlign.CENTER,
    });

    top.add_child(titles);
    top.add_child(summary);
    root.add_child(top);

    root.add_child(new St.Label({
        text: 'DAEMON',
        style_class: 'tss-section',
    }));

    const daemonRow = new St.BoxLayout({ style_class: 'tss-actions', x_expand: true });
    const startBtn = new St.Button({
        style_class: 'tss-primary-btn',
        child: new St.Label({ text: '▶ Start' }),
    });
    const stopBtn = new St.Button({
        style_class: 'tss-danger-btn',
        child: new St.Label({ text: '■ Stop' }),
    });
    const daemonStatusBtn = new St.Label({
        text: '…',
        style_class: statusBadgeClass('muted'),
        y_align: Clutter.ActorAlign.CENTER,
    });
    daemonRow.add_child(startBtn);
    daemonRow.add_child(stopBtn);
    daemonRow.add_child(daemonStatusBtn);
    root.add_child(daemonRow);

    root.add_child(new St.Label({
        text: 'TUNNEL ACTIONS',
        style_class: 'tss-section',
    }));

    const actions = new St.BoxLayout({ style_class: 'tss-actions', x_expand: true });

    const refreshBtn = new St.Button({
        style_class: 'tss-icon-btn',
        child: new St.Icon({ icon_name: 'view-refresh-symbolic', icon_size: 16 }),
    });
    const disconnectAllBtn = new St.Button({
        style_class: 'tss-danger-btn',
        child: new St.Label({ text: 'Disconnect all' }),
    });

    actions.add_child(disconnectAllBtn);
    actions.add_child(refreshBtn);
    root.add_child(actions);

    const apiLine = new St.Label({
        text: '',
        style_class: 'tss-api-line',
    });
    root.add_child(apiLine);

    let daemonBusy = false;

    const api = {
        root,
        onRefresh: null,
        onDisconnectAll: null,
        onDaemonStart: null,
        onDaemonStop: null,
        setSummary(text, kind = 'muted') {
            summary.text = text || '—';
            summary.style_class = statusBadgeClass(kind);
        },
        setApiLine(text) {
            apiLine.text = text || '';
        },
        setDaemonBusy(busy) {
            daemonBusy = !!busy;
            startBtn.reactive = !daemonBusy;
            stopBtn.reactive = !daemonBusy;
            startBtn.opacity = daemonBusy ? 120 : 255;
            stopBtn.opacity = daemonBusy ? 120 : 255;
            if (daemonBusy)
                daemonStatusBtn.text = 'Working…';
        },
        setOnline(ok, detail = '') {
            if (ok) {
                subtitle.text = 'daemon online';
                daemonStatusBtn.text = 'Online';
                daemonStatusBtn.style_class = statusBadgeClass('ok');
                api.setApiLine(detail);
            } else {
                subtitle.text = 'daemon offline';
                daemonStatusBtn.text = 'Offline';
                daemonStatusBtn.style_class = statusBadgeClass('bad');
                api.setSummary('Offline', 'bad');
                api.setApiLine(detail);
            }
        },
    };

    refreshBtn.connect('clicked', () => api.onRefresh?.());
    disconnectAllBtn.connect('clicked', () => api.onDisconnectAll?.());
    startBtn.connect('clicked', () => {
        if (!daemonBusy)
            api.onDaemonStart?.();
    });
    stopBtn.connect('clicked', () => {
        if (!daemonBusy)
            api.onDaemonStop?.();
    });

    return api;
}

export function summaryFromCounts(counts) {
    if (!counts)
        return { text: '—', kind: 'muted' };
    const connected = counts.connected || 0;
    const total = counts.total || 0;
    const bad = (counts.error || 0) + (counts.unreachable || 0);
    const busy = counts.connecting || 0;
    if (bad)
        return { text: `${bad} issue(s)`, kind: 'bad' };
    if (busy)
        return { text: `${busy} connecting`, kind: 'warn' };
    if (connected)
        return { text: `${connected}/${total} up`, kind: 'ok' };
    return { text: `${total} tunnels`, kind: 'muted' };
}

export { STATUS_META };
