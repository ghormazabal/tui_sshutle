/**
 * EditPanel — Panel lateral izquierdo para editar un túnel.
 *
 * No se inserta bajo la lista: vive a la izquierda de la columna principal.
 * Guardar / Cerrar / Cancelar lo ocultan y reducen el ancho del menú.
 */

import St from 'gi://St';
import Clutter from 'gi://Clutter';

const TYPES = ['sshuttle', 'reverse', 'both'];
const AUTH_MODES = [
    { id: 'key', label: 'key' },
    { id: 'password', label: 'password' },
    { id: 'key_password', label: 'key+password' },
];

function makeEntry(hint, initial) {
    const entry = new St.Entry({
        style_class: 'tss-edit-entry',
        hint_text: hint || '',
        can_focus: true,
        x_expand: true,
    });
    if (initial != null && initial !== '')
        entry.set_text(String(initial));
    entry.connect('button-press-event', () => {
        entry.clutter_text.grab_key_focus();
        return Clutter.EVENT_STOP;
    });
    return entry;
}

function makePasswordEntry(hint) {
    const entry = makeEntry(hint, '');
    try {
        entry.clutter_text.set_password_char('\u2022');
    } catch (_) {
        // GNOME 46: Clutter.Text.set_password_char
    }
    return entry;
}

function fieldRow(labelText, widget) {
    const col = new St.BoxLayout({
        vertical: true,
        style_class: 'tss-edit-field',
        x_expand: true,
    });
    col.add_child(new St.Label({
        text: labelText,
        style_class: 'tss-edit-label',
    }));
    col.add_child(widget);
    return col;
}

/**
 * @param {import('../apiClient.js').ApiClient} client
 */
export function createEditPanel(client) {
    const root = new St.BoxLayout({
        vertical: true,
        style_class: 'tss-panel tss-edit-panel',
        x_expand: true,
        visible: false,
    });

    const header = new St.BoxLayout({ style_class: 'tss-edit-header', x_expand: true });
    const title = new St.Label({
        text: 'EDIT TUNNEL',
        style_class: 'tss-section',
        x_expand: true,
    });
    const closeBtn = new St.Button({
        style_class: 'tss-log-btn',
        child: new St.Label({ text: 'Cerrar' }),
    });
    header.add_child(title);
    header.add_child(closeBtn);
    root.add_child(header);

    const form = new St.BoxLayout({
        vertical: true,
        style_class: 'tss-edit-form',
        x_expand: true,
    });
    root.add_child(form);

    const statusLbl = new St.Label({ text: '', style_class: 'tss-status' });
    root.add_child(statusLbl);

    let editingId = null;
    let hadDepends = false;
    let entries = {};
    let typeButtons = {};
    let authButtons = {};
    let selectedType = 'sshuttle';
    let selectedAuth = 'key';
    let hasPassword = false;
    let squidOn = false;
    let squidBtn = null;
    let vaultState = { storage: 'plain', exists: false, unlocked: false, locked: false };
    let selectedStorage = 'plain';
    let storageButtons = {};

    function setType(t) {
        selectedType = t;
        for (const [key, btn] of Object.entries(typeButtons))
            btn.style_class = key === t ? 'tss-filter active' : 'tss-filter';
        syncTypeVisibility();
    }

    function setAuth(mode) {
        selectedAuth = mode;
        for (const [key, btn] of Object.entries(authButtons))
            btn.style_class = key === mode ? 'tss-filter active' : 'tss-filter';
    }

    function passwordStatusText() {
        const vaultLocked = !!(vaultState && vaultState.storage === 'vault' && !vaultState.unlocked);
        if (vaultLocked || hasPassword === null)
            return 'Vault bloqueado — desbloqueá en DAEMON antes de guardar';
        return hasPassword ? 'Hay una contraseña guardada' : 'Sin contraseña';
    }

    function setStorage(mode) {
        selectedStorage = mode === 'vault' ? 'vault' : 'plain';
        for (const [key, btn] of Object.entries(storageButtons))
            btn.style_class = key === selectedStorage ? 'tss-filter active' : 'tss-filter';
        if (entries.storageWarn)
            entries.storageWarn.visible = selectedStorage === 'vault';
    }

    function syncTypeVisibility() {
        const needsNets = selectedType === 'sshuttle' || selectedType === 'both';
        const needsRev = selectedType === 'reverse' || selectedType === 'both';
        if (entries.networksRow)
            entries.networksRow.visible = needsNets;
        if (entries.portsRow)
            entries.portsRow.visible = needsRev;
        if (entries.squidRow)
            entries.squidRow.visible = needsRev;
    }

    function rebuildForm(tunnel) {
        form.destroy_all_children();
        entries = {};
        typeButtons = {};
        authButtons = {};
        storageButtons = {};

        entries.name = makeEntry('Nombre', tunnel.name || '');
        form.add_child(fieldRow('Nombre', entries.name));

        entries.description = makeEntry('Descripción', tunnel.description || '');
        form.add_child(fieldRow('Descripción', entries.description));

        entries.remote = makeEntry('alias o user@host', tunnel.remote || '');
        form.add_child(fieldRow('Remote SSH', entries.remote));

        const typeRow = new St.BoxLayout({ style_class: 'tss-filters', x_expand: true });
        for (const t of TYPES) {
            const btn = new St.Button({
                style_class: t === selectedType ? 'tss-filter active' : 'tss-filter',
                child: new St.Label({ text: t }),
            });
            btn.connect('clicked', () => setType(t));
            typeButtons[t] = btn;
            typeRow.add_child(btn);
        }
        form.add_child(fieldRow('Tipo', typeRow));

        // Networks: una CIDR por fila (vertical), + añadir / quitar.
        const netsList = new St.BoxLayout({
            vertical: true,
            style_class: 'tss-net-list',
            x_expand: true,
        });
        entries.networkEntries = [];

        function addNetworkRow(value) {
            const row = new St.BoxLayout({
                style_class: 'tss-net-row',
                x_expand: true,
            });
            const entry = makeEntry('10.10.0.0/24', value || '');
            entry.style_class = 'tss-edit-entry tss-net-entry';
            const removeBtn = new St.Button({
                style_class: 'tss-log-btn',
                child: new St.Label({ text: '×' }),
            });
            removeBtn.connect('clicked', () => {
                const idx = entries.networkEntries.indexOf(entry);
                if (idx >= 0)
                    entries.networkEntries.splice(idx, 1);
                netsList.remove_child(row);
                row.destroy();
            });
            row.add_child(entry);
            row.add_child(removeBtn);
            netsList.add_child(row);
            entries.networkEntries.push(entry);
        }

        const initialNets = Array.isArray(tunnel.networks) ? tunnel.networks : [];
        if (initialNets.length) {
            for (const n of initialNets)
                addNetworkRow(n);
        } else {
            addNetworkRow('');
        }

        const addNetBtn = new St.Button({
            style_class: 'tss-log-btn',
            child: new St.Label({ text: '+ Añadir red' }),
            x_expand: true,
        });
        addNetBtn.connect('clicked', () => addNetworkRow(''));

        const netsWrap = new St.BoxLayout({
            vertical: true,
            style_class: 'tss-net-wrap',
            x_expand: true,
        });
        netsWrap.add_child(netsList);
        netsWrap.add_child(addNetBtn);
        entries.networksRow = fieldRow('Networks (CIDR)', netsWrap);
        form.add_child(entries.networksRow);

        const portsBox = new St.BoxLayout({ style_class: 'tss-edit-ports', x_expand: true });
        entries.local_port = makeEntry('local', tunnel.local_port ?? 3128);
        entries.remote_port = makeEntry('remoto', tunnel.remote_port ?? 3128);
        portsBox.add_child(fieldRow('Puerto local', entries.local_port));
        portsBox.add_child(fieldRow('Puerto remoto', entries.remote_port));
        entries.portsRow = portsBox;
        form.add_child(portsBox);

        squidBtn = new St.Button({
            style_class: squidOn ? 'tss-primary-btn' : 'tss-log-btn',
            child: new St.Label({ text: squidOn ? 'Squid: ON' : 'Squid: OFF' }),
        });
        squidBtn.connect('clicked', () => {
            squidOn = !squidOn;
            squidBtn.style_class = squidOn ? 'tss-primary-btn' : 'tss-log-btn';
            squidBtn.child.text = squidOn ? 'Squid: ON' : 'Squid: OFF';
        });
        entries.squidRow = fieldRow('Proxy Squid', squidBtn);
        form.add_child(entries.squidRow);

        entries.depends_on = makeEntry('id del túnel padre (opcional)', tunnel.depends_on || '');
        form.add_child(fieldRow('depends_on', entries.depends_on));

        const authRow = new St.BoxLayout({ style_class: 'tss-filters', x_expand: true });
        for (const mode of AUTH_MODES) {
            const btn = new St.Button({
                style_class: mode.id === selectedAuth ? 'tss-filter active' : 'tss-filter',
                child: new St.Label({ text: mode.label }),
            });
            btn.connect('clicked', () => setAuth(mode.id));
            authButtons[mode.id] = btn;
            authRow.add_child(btn);
        }
        form.add_child(fieldRow('Auth SSH', authRow));

        const storageRow = new St.BoxLayout({ style_class: 'tss-filters', x_expand: true });
        storageButtons = {};
        for (const opt of [
            { id: 'plain', label: 'plano' },
            { id: 'vault', label: 'vault' },
        ]) {
            const btn = new St.Button({
                style_class: opt.id === selectedStorage ? 'tss-filter active' : 'tss-filter',
                child: new St.Label({ text: opt.label }),
            });
            btn.connect('clicked', () => setStorage(opt.id));
            storageButtons[opt.id] = btn;
            storageRow.add_child(btn);
        }
        form.add_child(fieldRow('Almacén de contraseña', storageRow));
        entries.storageWarn = new St.Label({
            text: 'Vault: cada arranque del daemon hay que ingresar la maestra en DAEMON. La extensión NO la guarda.',
            style_class: 'tss-status',
        });
        entries.storageWarn.visible = selectedStorage === 'vault';
        form.add_child(entries.storageWarn);

        entries.password = makePasswordEntry('Vacío = no cambiar');
        form.add_child(fieldRow('Contraseña SSH', entries.password));
        entries.passwordStatus = new St.Label({
            text: passwordStatusText(),
            style_class: 'tss-status',
        });
        form.add_child(entries.passwordStatus);

        const delPwBtn = new St.Button({
            style_class: 'tss-log-btn',
            child: new St.Label({ text: 'Borrar contraseña' }),
            x_expand: true,
        });
        delPwBtn.connect('clicked', () => deletePassword());
        form.add_child(delPwBtn);

        const actions = new St.BoxLayout({ style_class: 'tss-actions', x_expand: true });
        const saveBtn = new St.Button({
            style_class: 'tss-primary-btn',
            child: new St.Label({ text: 'Guardar' }),
        });
        const cancelBtn = new St.Button({
            style_class: 'tss-danger-btn',
            child: new St.Label({ text: 'Cancelar' }),
        });
        saveBtn.connect('clicked', () => save());
        cancelBtn.connect('clicked', () => api.hide());
        actions.add_child(saveBtn);
        actions.add_child(cancelBtn);
        form.add_child(actions);

        syncTypeVisibility();
    }

    async function save() {
        if (!editingId)
            return;
        statusLbl.text = 'Guardando…';

        const patch = {
            name: (entries.name.get_text() || '').trim(),
            description: (entries.description.get_text() || '').trim(),
            remote: (entries.remote.get_text() || '').trim(),
            type: selectedType,
        };

        if (selectedType === 'sshuttle' || selectedType === 'both') {
            const list = entries.networkEntries || [];
            patch.networks = list
                .map(e => (e.get_text() || '').trim())
                .filter(Boolean);
        }
        if (selectedType === 'reverse' || selectedType === 'both') {
            patch.local_port = parseInt(entries.local_port.get_text(), 10) || 3128;
            patch.remote_port = parseInt(entries.remote_port.get_text(), 10) || 3128;
            patch.squid = squidOn;
        }

        const dep = (entries.depends_on.get_text() || '').trim();
        if (dep)
            patch.depends_on = dep;
        else if (hadDepends)
            patch.depends_on = null;

        patch.auth_mode = selectedAuth;

        const pwd = entries.password ? (entries.password.get_text() || '') : '';
        const vaultLocked = selectedStorage === 'vault' && !(vaultState && vaultState.unlocked);

        if (pwd.trim() && vaultLocked) {
            statusLbl.text = 'Vault bloqueado: desbloqueá en DAEMON antes de guardar la contraseña.';
            return;
        }

        try {
            if (pwd.trim() && selectedStorage !== ((vaultState && vaultState.storage) || 'plain'))
                await client.setPasswordStorage(selectedStorage);
            const data = await client.updateTunnel(editingId, patch);
            if (pwd.trim())
                await client.setPassword(editingId, pwd);
            statusLbl.text = data.message || 'Guardado';
            api.onSaved?.(data.tunnel || null);
            api.hide();
        } catch (e) {
            statusLbl.text = String(e.message || e);
        }
    }

    async function deletePassword() {
        if (!editingId)
            return;
        statusLbl.text = 'Borrando contraseña…';
        try {
            await client.deletePassword(editingId);
            hasPassword = false;
            if (entries.password)
                entries.password.set_text('');
            if (entries.passwordStatus)
                entries.passwordStatus.text = passwordStatusText();
            statusLbl.text = 'Contraseña borrada';
        } catch (e) {
            statusLbl.text = String(e.message || e);
        }
    }

    const api = {
        root,
        onSaved: null,
        onClose: null,
        setVaultStatus(st) {
            vaultState = st || { storage: 'plain', exists: false, unlocked: false, locked: false };
            if (!api.isOpen())
                selectedStorage = vaultState.storage === 'vault' ? 'vault' : 'plain';
            if (entries.passwordStatus)
                entries.passwordStatus.text = passwordStatusText();
        },
        isOpen() {
            return root.visible;
        },
        editingId() {
            return editingId;
        },
        hide() {
            editingId = null;
            root.visible = false;
            form.destroy_all_children();
            entries = {};
            typeButtons = {};
            authButtons = {};
            storageButtons = {};
            statusLbl.text = '';
            api.onClose?.();
        },
        show(tunnel) {
            if (!tunnel || !tunnel.id)
                return;
            editingId = String(tunnel.id);
            hadDepends = !!tunnel.depends_on;
            selectedType = tunnel.type || 'sshuttle';
            selectedAuth = tunnel.auth_mode || 'key';
            hasPassword = tunnel.has_password === null ? null : !!tunnel.has_password;
            selectedStorage = (vaultState && vaultState.storage) === 'vault' ? 'vault' : 'plain';
            squidOn = !!tunnel.squid;
            root.visible = true;
            title.text = `EDIT · ${tunnel.name || tunnel.id}`;
            statusLbl.text = `id: ${editingId} (fijo)`;
            rebuildForm(tunnel);
        },
    };

    closeBtn.connect('clicked', () => api.hide());
    return api;
}
