/**
 * TunnelsPanel — Buscador + filtros + paginación (5 por página) + toggle.
 */

import St from 'gi://St';
import Clutter from 'gi://Clutter';

import { STATUS_META, formatBps, sparkline } from '../apiClient.js';
import { statusBadgeClass } from './HeaderPanel.js';

/** Ítems visibles por página en el listado del panel. */
const PAGE_SIZE = 5;

const FILTERS = [
    { id: 'all', label: 'Todos' },
    { id: 'connected', label: 'Connected' },
    { id: 'busy', label: 'In progress' },
    { id: 'down', label: 'Down' },
];

function matchesFilter(tunnel, filterId) {
    const s = tunnel.status || 'disconnected';
    if (filterId === 'all')
        return true;
    if (filterId === 'connected')
        return s === 'connected';
    if (filterId === 'busy')
        return s === 'connecting' || s === 'probing' || s === 'slow';
    if (filterId === 'down')
        return s === 'disconnected' || s === 'error' || s === 'unreachable';
    return true;
}

/** Búsqueda por nombre, id, remote, description o tipo. */
function matchesQuery(tunnel, query) {
    if (!query)
        return true;
    const hay = [
        tunnel.name,
        tunnel.id,
        tunnel.remote,
        tunnel.description,
        tunnel.type,
    ].join(' ').toLowerCase();
    return hay.includes(query);
}

function typeTag(type) {
    switch (type) {
    case 'reverse':
        return 'REV';
    case 'both':
        return 'BOTH';
    default:
        return 'VPN';
    }
}

/**
 * @param {import('../apiClient.js').ApiClient} client
 */
export function createTunnelsPanel(client) {
    const root = new St.BoxLayout({
        vertical: true,
        style_class: 'tss-panel',
        x_expand: true,
    });

    root.add_child(new St.Label({
        text: 'TUNNELS',
        style_class: 'tss-section',
    }));

    // --- Buscador ---
    const search = new St.Entry({
        style_class: 'tss-search',
        hint_text: 'Buscar por nombre, host, id…',
        can_focus: true,
        x_expand: true,
    });
    // Evita que el menú popup robe el foco al escribir.
    search.connect('button-press-event', () => {
        search.clutter_text.grab_key_focus();
        return Clutter.EVENT_STOP;
    });
    root.add_child(search);

    // --- Filtros de estado ---
    const filters = new St.BoxLayout({ style_class: 'tss-filters', x_expand: true });
    const filterButtons = {};
    let activeFilter = 'all';
    let query = '';
    let page = 0;

    for (const f of FILTERS) {
        const btn = new St.Button({
            style_class: f.id === activeFilter ? 'tss-filter active' : 'tss-filter',
            child: new St.Label({ text: f.label }),
        });
        btn.connect('clicked', () => {
            activeFilter = f.id;
            page = 0;
            for (const [id, b] of Object.entries(filterButtons))
                b.style_class = id === activeFilter ? 'tss-filter active' : 'tss-filter';
            api._paint();
        });
        filterButtons[f.id] = btn;
        filters.add_child(btn);
    }
    root.add_child(filters);

    const list = new St.BoxLayout({
        vertical: true,
        style_class: 'tss-entity-list',
        x_expand: true,
    });
    root.add_child(list);

    // --- Paginación ---
    const pager = new St.BoxLayout({ style_class: 'tss-pager', x_expand: true });
    const prevBtn = new St.Button({
        style_class: 'tss-pager-btn',
        child: new St.Label({ text: '‹ Ant' }),
    });
    const pageLbl = new St.Label({
        text: '',
        style_class: 'tss-pager-label',
        x_expand: true,
        x_align: Clutter.ActorAlign.CENTER,
    });
    const nextBtn = new St.Button({
        style_class: 'tss-pager-btn',
        child: new St.Label({ text: 'Sig ›' }),
    });
    prevBtn.connect('clicked', () => {
        if (page > 0) {
            page -= 1;
            api._paint();
        }
    });
    nextBtn.connect('clicked', () => {
        page += 1;
        api._paint();
    });
    pager.add_child(prevBtn);
    pager.add_child(pageLbl);
    pager.add_child(nextBtn);
    root.add_child(pager);

    const footer = new St.Label({ text: '', style_class: 'tss-status' });
    root.add_child(footer);

    search.clutter_text.connect('text-changed', () => {
        query = (search.get_text() || '').trim().toLowerCase();
        page = 0;
        api._paint();
    });

    const api = {
        root,
        onToggle: null,
        onSelect: null,
        onEdit: null,
        _lastTunnels: [],

        /** Filtra + pagina el snapshot actual y redibuja la lista. */
        _paint() {
            list.destroy_all_children();
            const filtered = (api._lastTunnels || [])
                .filter(t => matchesFilter(t, activeFilter))
                .filter(t => matchesQuery(t, query));

            const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
            if (page >= totalPages)
                page = totalPages - 1;
            if (page < 0)
                page = 0;

            const start = page * PAGE_SIZE;
            const slice = filtered.slice(start, start + PAGE_SIZE);

            if (!filtered.length) {
                list.add_child(new St.Label({
                    text: query || activeFilter !== 'all'
                        ? 'Sin túneles en este filtro / búsqueda'
                        : 'Sin túneles',
                    style_class: 'tss-empty',
                }));
            } else {
                for (const t of slice)
                    list.add_child(buildRow(t, api));
            }

            pageLbl.text = filtered.length
                ? `Pág. ${page + 1} / ${totalPages}`
                : '—';
            prevBtn.reactive = page > 0;
            nextBtn.reactive = page < totalPages - 1 && filtered.length > 0;
            prevBtn.opacity = prevBtn.reactive ? 255 : 100;
            nextBtn.opacity = nextBtn.reactive ? 255 : 100;

            const up = api._lastTunnels.filter(t => t.status === 'connected').length;
            const showing = slice.length;
            footer.text = `${api._lastTunnels.length} total · ${up} up · ${filtered.length} filtrados · ${showing} en página`;
        },

        render(tunnels) {
            api._lastTunnels = tunnels || [];
            api._paint();
        },

        setError(msg) {
            list.destroy_all_children();
            list.add_child(new St.Label({
                text: msg || 'Error',
                style_class: 'tss-empty',
            }));
            pageLbl.text = '—';
            footer.text = '';
        },
    };

    return api;
}

function buildRow(tunnel, panelApi) {
    const meta = STATUS_META[tunnel.status] || STATUS_META.disconnected;
    const nets = Array.isArray(tunnel.networks) ? tunnel.networks.length : 0;

    const box = new St.BoxLayout({
        vertical: true,
        style_class: 'tss-entity',
        x_expand: true,
    });

    const top = new St.BoxLayout({ style_class: 'tss-entity-top', x_expand: true });
    const left = new St.BoxLayout({ vertical: true, x_expand: true });

    left.add_child(new St.Label({
        text: String(tunnel.name || tunnel.id || ''),
        style_class: 'tss-entity-name',
    }));

    const detail = [
        typeTag(tunnel.type),
        tunnel.remote || '',
        nets ? `${nets} net` : '',
    ].filter(Boolean).join(' · ');

    left.add_child(new St.Label({
        text: detail,
        style_class: 'tss-entity-detail',
    }));

    const actions = new St.BoxLayout({
        style_class: 'tss-row-actions',
        y_align: Clutter.ActorAlign.CENTER,
    });

    // Botón Edit → panel de atributos; Log → detalle/tráfico.
    const editBtn = new St.Button({
        style_class: 'tss-log-btn',
        child: new St.Label({ text: 'Edit' }),
    });
    editBtn.connect('clicked', () => panelApi.onEdit?.(tunnel));

    const logBtn = new St.Button({
        style_class: 'tss-log-btn',
        child: new St.Label({ text: 'Log' }),
    });
    logBtn.connect('clicked', () => panelApi.onSelect?.(tunnel));

    const badge = new St.Button({
        style_class: statusBadgeClass(meta.kind),
        child: new St.Label({ text: meta.label }),
    });
    badge.connect('clicked', () => panelApi.onToggle?.(tunnel.id));

    actions.add_child(editBtn);
    actions.add_child(logBtn);
    actions.add_child(badge);
    top.add_child(left);
    top.add_child(actions);
    box.add_child(top);

    const hist = Array.isArray(tunnel.traffic_history) ? tunnel.traffic_history : [];
    const hasTraffic = hist.some(v => v > 0) || tunnel.status === 'connected';
    if (hasTraffic) {
        const trafficRow = new St.BoxLayout({ style_class: 'tss-traffic-row', x_expand: true });
        trafficRow.add_child(new St.Label({
            text: sparkline(hist, 28),
            style_class: 'tss-spark',
            x_expand: true,
        }));
        trafficRow.add_child(new St.Label({
            text: formatBps(tunnel.traffic_bps),
            style_class: 'tss-bps',
        }));
        box.add_child(trafficRow);
    }

    return box;
}
