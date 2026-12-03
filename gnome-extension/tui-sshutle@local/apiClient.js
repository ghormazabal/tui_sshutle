/**
 * apiClient.js — Cliente HTTP hacia el daemon TuiSshuttle.
 *
 * Habla con la API REST local (por defecto http://127.0.0.1:18765) usando
 * libsoup (Soup.Session), el mismo patrón que otras extensiones del host
 * (my-jira, etc.). Toda la UI del panel pasa por esta clase: no lanza
 * docker/sshuttle directamente.
 */

import GLib from 'gi://GLib';
import Soup from 'gi://Soup';

/** Colores / etiquetas de estado alineados con TunnelManager. */
export const STATUS_META = {
    connected:    { label: 'Connected',  kind: 'ok' },
    connecting:   { label: 'Connecting', kind: 'warn' },
    probing:      { label: 'Probing',    kind: 'warn' },
    slow:         { label: 'Slow',       kind: 'warn' },
    error:        { label: 'Error',      kind: 'bad' },
    unreachable:  { label: 'Unreachable', kind: 'bad' },
    disconnected: { label: 'Offline',    kind: 'muted' },
};

/**
 * Convierte un historial de bytes/s en una sparkline Unicode (bloques).
 * Útil en St.Label sin widgets de canvas.
 */
export function sparkline(history, width = 24) {
    const bars = ' ▁▂▃▄▅▆▇█';
    if (!Array.isArray(history) || !history.length)
        return bars[0].repeat(width);
    const slice = history.slice(-width);
    const max = Math.max(...slice, 1);
    return slice.map(v => {
        const idx = Math.min(bars.length - 1, Math.round((v / max) * (bars.length - 1)));
        return bars[idx];
    }).join('');
}

/** Formatea bytes/s a cadena legible (B/s, KB/s, MB/s). */
export function formatBps(bps) {
    const n = Number(bps) || 0;
    if (n < 1024)
        return `${n} B/s`;
    if (n < 1024 * 1024)
        return `${(n / 1024).toFixed(1)} KB/s`;
    return `${(n / (1024 * 1024)).toFixed(1)} MB/s`;
}

export class ApiClient {
    /**
     * @param {imports.gi.Gio.Settings} settings GSettings de la extensión
     */
    constructor(settings) {
        this._settings = settings;
        this._session = new Soup.Session();
        // Timeout corto: si el daemon está caído, el panel no debe colgarse.
        this._session.timeout = 5;
    }

    panelWidth() {
        return this._settings.get_int('panel-width') || 520;
    }

    refreshSeconds() {
        return Math.max(1, this._settings.get_int('refresh-seconds') || 3);
    }

    baseUrl() {
        return (this._settings.get_string('api-base-url') || 'http://127.0.0.1:18765')
            .replace(/\/$/, '');
    }

    _token() {
        return (this._settings.get_string('api-token') || '').trim();
    }

    /**
     * Request JSON genérico.
     * @param {'GET'|'POST'|'PUT'|'PATCH'|'DELETE'} method
     * @param {string} path  p.ej. '/api/tunnels'
     * @param {object|null} body
     */
    async request(method, path, body = null) {
        const url = `${this.baseUrl()}${path}`;
        const message = Soup.Message.new(method, url);
        if (!message)
            throw new Error(`URL inválida: ${url}`);

        message.request_headers.append('Accept', 'application/json');
        const token = this._token();
        if (token)
            message.request_headers.append('X-Tui-Sshuttle-Token', token);

        if (method === 'POST' || method === 'PUT' || method === 'PATCH') {
            const payload = JSON.stringify(body ?? {});
            message.request_headers.append('Content-Type', 'application/json');
            message.set_request_body_from_bytes(
                'application/json',
                new GLib.Bytes(new TextEncoder().encode(payload)),
            );
        }

        let bytes;
        try {
            bytes = await this._session.send_and_read_async(
                message,
                GLib.PRIORITY_DEFAULT,
                null,
            );
        } catch (e) {
            throw new Error(`Daemon no alcanzable (${this.baseUrl()}): ${e.message || e}`);
        }

        const status = message.get_status();
        const text = new TextDecoder().decode(bytes.get_data());
        let data = null;
        try {
            data = text ? JSON.parse(text) : null;
        } catch (_) {
            data = { raw: text };
        }

        if (status < 200 || status >= 300) {
            const err = (data && (data.error || data.message)) || text.slice(0, 200);
            throw new Error(`HTTP ${status}: ${err}`);
        }
        return data;
    }

    health() {
        return this.request('GET', '/api/health');
    }

    getTunnels() {
        return this.request('GET', '/api/tunnels');
    }

    connect(id) {
        return this.request('POST', `/api/tunnels/${encodeURIComponent(id)}/connect`);
    }

    disconnect(id) {
        return this.request('POST', `/api/tunnels/${encodeURIComponent(id)}/disconnect`);
    }

    toggle(id) {
        return this.request('POST', `/api/tunnels/${encodeURIComponent(id)}/toggle`);
    }

    connectAll() {
        return this.request('POST', '/api/tunnels/connect-all');
    }

    disconnectAll() {
        return this.request('POST', '/api/tunnels/disconnect-all');
    }

    getLog(id) {
        return this.request('GET', `/api/tunnels/${encodeURIComponent(id)}/log`);
    }

    /** Actualiza definición YAML del túnel (PUT). */
    updateTunnel(id, patch) {
        return this.request('PUT', `/api/tunnels/${encodeURIComponent(id)}`, patch);
    }

    /** Guarda contraseña SSH. Nunca llega en el snapshot; no rellenar el campo. */
    setPassword(id, password, authMode) {
        const body = { password };
        if (authMode)
            body.auth_mode = authMode;
        return this.request('PUT', `/api/tunnels/${encodeURIComponent(id)}/password`, body);
    }

    deletePassword(id) {
        return this.request('DELETE', `/api/tunnels/${encodeURIComponent(id)}/password`);
    }

    getVaultStatus() {
        return this.request('GET', '/api/vault/status');
    }

    unlockVault(master, confirm) {
        const body = { master };
        if (confirm != null && confirm !== '')
            body.confirm = confirm;
        return this.request('POST', '/api/vault/unlock', body);
    }

    lockVault() {
        return this.request('POST', '/api/vault/lock', {});
    }

    setPasswordStorage(mode) {
        return this.request('PUT', '/api/vault/storage', { password_storage: mode });
    }
}
