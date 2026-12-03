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
    function makeMaskedEntry(hint) {
        const entry = new St.Entry({
            style_class: 'tss-edit-entry',
            hint_text: hint || '',
            can_focus: true,
            x_expand: true,
        });
        try {
            entry.clutter_text.set_password_char('\u2022');
        } catch (_) {
        }
        entry.connect('button-press-event', () => {
            entry.clutter_text.grab_key_focus();
            return Clutter.EVENT_STOP;
        });
        return entry;
    }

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

    const vaultRow = new St.BoxLayout({ style_class: 'tss-actions', x_expand: true });
    const vaultLabel = new St.Label({
        text: 'Almacén: plano',
        style_class: statusBadgeClass('muted'),
        y_align: Clutter.ActorAlign.CENTER,
    });
    const vaultUnlockBtn = new St.Button({
        style_class: 'tss-primary-btn',
        child: new St.Label({ text: 'Desbloquear' }),
    });
    const vaultLockBtn = new St.Button({
        style_class: 'tss-danger-btn',
        child: new St.Label({ text: 'Bloquear' }),
    });
    vaultRow.add_child(vaultLabel);
    vaultRow.add_child(vaultUnlockBtn);
    vaultRow.add_child(vaultLockBtn);
    root.add_child(vaultRow);

    const vaultForm = new St.BoxLayout({
        vertical: true,
        style_class: 'tss-edit-form',
        x_expand: true,
        visible: false,
    });
    const vaultWarn = new St.Label({
        text: 'La extensión NO guarda la maestra. Cada arranque del daemon hay que desbloquear.',
        style_class: 'tss-status',
    });
    const vaultMaster = makeMaskedEntry('Contraseña maestra');
    const vaultConfirm = makeMaskedEntry('Confirmá la maestra (solo al crear)');
    const vaultFormErr = new St.Label({ text: '', style_class: 'tss-status' });
    const vaultFormBtns = new St.BoxLayout({ style_class: 'tss-actions', x_expand: true });
    const vaultOkBtn = new St.Button({
        style_class: 'tss-primary-btn',
        child: new St.Label({ text: 'OK' }),
    });
    const vaultCancelBtn = new St.Button({
        style_class: 'tss-log-btn',
        child: new St.Label({ text: 'Cancelar' }),
    });
    vaultFormBtns.add_child(vaultOkBtn);
    vaultFormBtns.add_child(vaultCancelBtn);
    vaultForm.add_child(vaultWarn);
    vaultForm.add_child(vaultMaster);
    vaultForm.add_child(vaultConfirm);
    vaultForm.add_child(vaultFormErr);
    vaultForm.add_child(vaultFormBtns);
    root.add_child(vaultForm);

    let vaultState = { storage: 'plain', exists: false, unlocked: false, locked: false };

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

    function vaultStatusText(st) {
        const storage = (st && st.storage) || 'plain';
        const exists = !!(st && st.exists);
        const unlocked = !!(st && st.unlocked);
        if (storage === 'plain') {
            if (!exists)
                return 'Almacén: plano';
            return unlocked ? 'Almacén: plano · Vault: desbloqueado' : 'Almacén: plano · Vault: bloqueado';
        }
        if (!exists)
            return 'Vault: no creado';
        return unlocked ? 'Vault: desbloqueado' : 'Vault: bloqueado';
    }

    const api = {
        root,
        onRefresh: null,
        onDisconnectAll: null,
        onDaemonStart: null,
        onDaemonStop: null,
        onVaultUnlock: null,
        onVaultLock: null,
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
        setVaultStatus(st) {
            vaultState = st || { storage: 'plain', exists: false, unlocked: false, locked: false };
            vaultLabel.text = vaultStatusText(vaultState);
            const unlocked = !!(vaultState.unlocked);
            vaultLabel.style_class = statusBadgeClass(
                unlocked ? 'ok' : (vaultState.storage === 'vault' ? 'warn' : 'muted')
            );
        },
        hideVaultForm() {
            vaultForm.visible = false;
            vaultMaster.set_text('');
            vaultConfirm.set_text('');
            vaultFormErr.text = '';
        },
    };

    vaultUnlockBtn.connect('clicked', () => {
        const creating = !vaultState.exists;
        vaultConfirm.visible = creating;
        vaultWarn.text = creating
            ? 'Crear vault: cada arranque del daemon hay que ingresar la maestra. La extensión NO la guarda.'
            : 'La extensión NO guarda la maestra. Cada arranque del daemon hay que desbloquear.';
        vaultForm.visible = true;
        vaultFormErr.text = '';
        vaultMaster.set_text('');
        vaultConfirm.set_text('');
    });
    vaultLockBtn.connect('clicked', () => api.onVaultLock?.());
    vaultCancelBtn.connect('clicked', () => api.hideVaultForm());
    vaultOkBtn.connect('clicked', () => {
        const master = vaultMaster.get_text() || '';
        const confirm = vaultConfirm.visible ? (vaultConfirm.get_text() || '') : null;
        api.onVaultUnlock?.(master, confirm, msg => {
            vaultFormErr.text = msg || '';
        });
    });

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
