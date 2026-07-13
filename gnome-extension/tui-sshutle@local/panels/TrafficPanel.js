/**
 * TrafficPanel — Detalle del túnel: sparklines + log (crash-safe).
 *
 * St.Label / Pango pueden tumbar GNOME Shell con ANSI, NUL o UTF-8 inválido
 * en la salida de sshuttle/ssh. Por eso:
 * - sanitizamos cada línea
 * - un solo Label para el bloque de log (no N actores)
 * - token de generación para ignorar respuestas async obsoletas
 */

import St from 'gi://St';

import { formatBps, sparkline } from '../apiClient.js';

/** Quita ANSI, controles y recorta para Pango/Clutter. */
function sanitizeLine(raw, maxLen = 100) {
    let s = String(raw ?? '');
    // Secuencias ANSI típicas de terminal.
    s = s.replace(/\x1b\[[0-9;]*[A-Za-z]/g, '');
    s = s.replace(/\x1b\][^\x07]*\x07/g, '');
    // Controles excepto tab/newline → espacio.
    s = s.replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/g, ' ');
    s = s.replace(/\s+/g, ' ').trim();
    if (s.length > maxLen)
        s = `${s.slice(0, maxLen)}…`;
    return s || ' ';
}

function safeText(value, fallback = '') {
    try {
        return sanitizeLine(value, 200) || fallback;
    } catch (_) {
        return fallback;
    }
}

/**
 * @param {import('../apiClient.js').ApiClient} client
 */
export function createTrafficPanel(client) {
    const root = new St.BoxLayout({
        vertical: true,
        style_class: 'tss-panel tss-traffic-panel',
        x_expand: true,
    });

    root.add_child(new St.Label({
        text: 'DETAIL / LOG',
        style_class: 'tss-section',
    }));

    const title = new St.Label({ text: 'Selecciona un túnel', style_class: 'tss-entity-name' });
    root.add_child(title);

    const sparkMain = new St.Label({ text: ' ', style_class: 'tss-spark-lg' });
    const sparkMeta = new St.Label({ text: ' ', style_class: 'tss-entity-detail' });
    root.add_child(sparkMain);
    root.add_child(sparkMeta);

    const sparkRev = new St.Label({ text: ' ', style_class: 'tss-spark-lg tss-spark-rev' });
    const sparkRevMeta = new St.Label({ text: ' ', style_class: 'tss-entity-detail' });
    root.add_child(sparkRev);
    root.add_child(sparkRevMeta);

    // Un solo label multilínea: más estable que destroy/add de muchos hijos.
    const logLabel = new St.Label({
        text: '(elige Log en un túnel)',
        style_class: 'tss-log-line',
    });
    logLabel.clutter_text.set_line_wrap(true);

    const logBox = new St.BoxLayout({
        vertical: true,
        style_class: 'tss-log',
        x_expand: true,
    });
    logBox.add_child(logLabel);
    root.add_child(logBox);

    let selectedId = null;
    let requestGen = 0;

    function setSparks(tunnel) {
        const name = safeText(tunnel.name || tunnel.id, tunnel.id);
        const status = safeText(tunnel.status, '?');
        title.text = `${name} · ${status}`;

        const hist = Array.isArray(tunnel.traffic_history) ? tunnel.traffic_history : [];
        sparkMain.text = sparkline(hist, 40) || ' ';
        sparkMeta.text = `vpn · ${formatBps(tunnel.traffic_bps)}`;

        const tType = tunnel.type || 'sshuttle';
        if (tType === 'both') {
            const revHist = Array.isArray(tunnel.reverse_traffic_history)
                ? tunnel.reverse_traffic_history
                : [];
            sparkRev.text = sparkline(revHist, 40) || ' ';
            const revSt = tunnel.reverse_status ? ` · ${tunnel.reverse_status}` : '';
            sparkRevMeta.text = `reverse · ${formatBps(tunnel.reverse_traffic_bps)}${revSt}`;
        } else if (tType === 'reverse') {
            sparkRev.text = sparkline(hist, 40) || ' ';
            sparkRevMeta.text = `reverse · ${formatBps(tunnel.traffic_bps)}`;
        } else {
            sparkRev.text = ' ';
            sparkRevMeta.text = ' ';
        }
    }

    const api = {
        root,
        selectedId() {
            return selectedId;
        },

        /**
         * Carga detalle + log. No lanza: cualquier fallo se muestra en el panel.
         * @param {object} tunnel
         */
        async show(tunnel) {
            const gen = ++requestGen;

            if (!tunnel || !tunnel.id) {
                selectedId = null;
                title.text = 'Selecciona un túnel';
                sparkMain.text = ' ';
                sparkMeta.text = ' ';
                sparkRev.text = ' ';
                sparkRevMeta.text = ' ';
                logLabel.text = '(elige Log en un túnel)';
                return;
            }

            selectedId = String(tunnel.id);
            try {
                setSparks(tunnel);
                logLabel.text = 'Cargando log…';
            } catch (e) {
                logLabel.text = safeText(e.message || e, 'Error al pintar detalle');
                return;
            }

            try {
                const data = await client.getLog(selectedId);
                // Respuesta obsoleta (el usuario eligió otro túnel mientras tanto).
                if (gen !== requestGen || selectedId !== String(tunnel.id))
                    return;

                const mainLines = Array.isArray(data && data.lines) ? data.lines : [];
                const revLines = Array.isArray(data && data.reverse_lines) ? data.reverse_lines : [];
                const parts = [];
                for (const line of mainLines.slice(-10))
                    parts.push(sanitizeLine(line, 100));
                for (const line of revLines.slice(-4))
                    parts.push(sanitizeLine(`[rev] ${line}`, 100));

                logLabel.text = parts.length ? parts.join('\n') : '(sin salida aún)';
            } catch (e) {
                if (gen !== requestGen)
                    return;
                logLabel.text = safeText(e.message || e, 'Error al leer log');
            }
        },

        updateTraffic(tunnel) {
            if (!tunnel || String(tunnel.id) !== selectedId)
                return;
            try {
                setSparks(tunnel);
            } catch (_) {
                /* no tumbar el shell en el timer de refresco */
            }
        },
    };

    return api;
}
