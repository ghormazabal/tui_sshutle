/**
 * extension.js — Indicador de panel GNOME para TuiSshuttle.
 *
 * Muestra un icono en la barra superior. Al abrirlo: buscar túneles, paginar
 * de 5 en 5, conectar/desconectar, y arrancar/detener el contenedor daemon
 * (vía ./daemon.sh en project-path).
 *
 * Requiere GNOME Shell 46+ (ES modules).
 */

import GObject from 'gi://GObject';
import GLib from 'gi://GLib';
import St from 'gi://St';

import { Extension } from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import { ApiClient } from './apiClient.js';
import { runDaemonScript } from './daemonControl.js';
import { createHeader, summaryFromCounts } from './panels/HeaderPanel.js';
import { createTunnelsPanel } from './panels/TunnelsPanel.js';
import { createTrafficPanel } from './panels/TrafficPanel.js';

const PanelIndicator = GObject.registerClass(
class PanelIndicator extends PanelMenu.Button {
    _init(extension) {
        super._init(0.0, 'TUI Sshuttle');
        this._extension = extension;
        this._settings = extension.getSettings();
        this._client = new ApiClient(this._settings);
        this._timer = 0;
        this._busy = false;
        this._daemonBusy = false;

        this._icon = new St.Icon({
            icon_name: 'network-transmit-receive-symbolic',
            style_class: 'system-status-icon',
        });
        this._dot = new St.Label({
            text: '●',
            style_class: 'tss-panel-dot',
            style: 'color: #c0bfbc; font-size: 11px;',
        });
        const box = new St.BoxLayout({ style_class: 'panel-status-menu-box' });
        box.add_child(this._icon);
        box.add_child(this._dot);
        this.add_child(box);

        this._buildMenu();
        this._armTimer();

        this.menu.connect('open-state-changed', (_menu, open) => {
            if (open)
                this._refreshAll();
        });

        this._settingsChangedId = this._settings.connect('changed', () => {
            this._armTimer();
            if (this.menu.isOpen)
                this._refreshAll();
        });
    }

    _projectPath() {
        return (this._settings.get_string('project-path') || '').trim();
    }

    _buildMenu() {
        const width = this._client.panelWidth();
        this._shell = new St.BoxLayout({
            vertical: true,
            style_class: 'tss-shell',
        });
        this._shell.set_width(width);

        this._header = createHeader(this._client);
        this._tunnels = createTunnelsPanel(this._client);
        this._traffic = createTrafficPanel(this._client);

        this._header.onRefresh = () => this._refreshAll();
        this._header.onDisconnectAll = async () => {
            try {
                await this._client.disconnectAll();
            } catch (e) {
                this._header.setApiLine(String(e.message || e));
            }
            this._refreshAll();
        };
        this._header.onDaemonStart = () => this._daemonAction('start');
        this._header.onDaemonStop = () => this._daemonAction('stop');

        this._tunnels.onToggle = async id => {
            try {
                await this._client.toggle(id);
            } catch (e) {
                this._header.setApiLine(String(e.message || e));
            }
            this._refreshAll();
        };
        this._tunnels.onSelect = tunnel => {
            // Fire-and-forget; TrafficPanel captura errores internamente.
            this._traffic.show(tunnel).catch(e => {
                this._header.setApiLine(String(e.message || e));
            });
        };

        this._shell.add_child(this._header.root);
        this._shell.add_child(this._tunnels.root);
        this._shell.add_child(this._traffic.root);

        const item = new PopupMenu.PopupBaseMenuItem({
            reactive: false,
            can_focus: false,
        });
        item.setOrnament(PopupMenu.Ornament.HIDDEN);
        item.add_child(this._shell);
        this.menu.addMenuItem(item);
    }

    async _daemonAction(subcommand) {
        if (this._daemonBusy)
            return;
        this._daemonBusy = true;
        this._header.setDaemonBusy(true);
        this._header.setApiLine(`${subcommand} daemon…`);
        try {
            const result = await runDaemonScript(this._projectPath(), subcommand);
            const msg = (result.stdout || '').split('\n').filter(Boolean).pop() ||
                `daemon.sh ${subcommand} OK`;
            this._header.setApiLine(msg);
        } catch (e) {
            this._header.setApiLine(String(e.message || e));
        } finally {
            this._daemonBusy = false;
            this._header.setDaemonBusy(false);
            // Tras start la API tarda un momento en escuchar.
            GLib.timeout_add(GLib.PRIORITY_DEFAULT, 1500, () => {
                this._refreshAll();
                return GLib.SOURCE_REMOVE;
            });
        }
    }

    _setDot(kind) {
        const colors = {
            ok: '#2ec27e',
            warn: '#e5a50a',
            bad: '#e01b24',
            muted: '#c0bfbc',
        };
        this._dot.style = `color: ${colors[kind] || colors.muted}; font-size: 11px;`;
    }

    _armTimer() {
        if (this._timer) {
            GLib.source_remove(this._timer);
            this._timer = 0;
        }
        const secs = this._client.refreshSeconds();
        this._timer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, secs, () => {
            this._refreshAll({ quiet: !this.menu.isOpen });
            return GLib.SOURCE_CONTINUE;
        });
    }

    async _refreshAll({ quiet = false } = {}) {
        if (this._busy)
            return;
        this._busy = true;
        try {
            const data = await this._client.getTunnels();
            const summary = summaryFromCounts(data.counts);
            this._setDot(summary.kind);

            if (!quiet) {
                this._header.setOnline(true, this._client.baseUrl());
                this._header.setSummary(summary.text, summary.kind);
                this._tunnels.render(data.tunnels || []);

                const sel = this._traffic.selectedId();
                if (sel) {
                    const t = (data.tunnels || []).find(x => x.id === sel);
                    if (t)
                        this._traffic.updateTraffic(t);
                }
            }
        } catch (e) {
            this._setDot('bad');
            if (!quiet) {
                this._header.setOnline(false, String(e.message || e));
                this._tunnels.setError(
                    'Daemon offline. Usa ▶ Start o: ./daemon.sh start'
                );
            }
        } finally {
            this._busy = false;
        }
    }

    destroy() {
        if (this._timer) {
            GLib.source_remove(this._timer);
            this._timer = 0;
        }
        if (this._settingsChangedId) {
            this._settings.disconnect(this._settingsChangedId);
            this._settingsChangedId = 0;
        }
        super.destroy();
    }
});

export default class TuiSshuttleExtension extends Extension {
    enable() {
        this._indicator = new PanelIndicator(this);
        Main.panel.addToStatusArea(this.uuid, this._indicator);
    }

    disable() {
        this._indicator?.destroy();
        this._indicator = null;
    }
}
