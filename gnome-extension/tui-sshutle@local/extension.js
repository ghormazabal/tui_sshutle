/**
 * extension.js — Indicador de panel GNOME para TuiSshuttle.
 *
 * Layout:
 *   [ Edit (izquierda, opcional) | Main (header + tunnels + log) ]
 * El formulario de edición no alarga el menú hacia abajo: abre un panel
 * lateral y al Guardar/Cerrar se oculta reduciendo el ancho.
 */

import GObject from 'gi://GObject';
import GLib from 'gi://GLib';
import St from 'gi://St';

import { Extension } from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import { ApiClient } from './apiClient.js';
import { runDaemonScript, resolveProjectPath, waitForApi } from './daemonControl.js';
import { createHeader, summaryFromCounts } from './panels/HeaderPanel.js';
import { createTunnelsPanel } from './panels/TunnelsPanel.js';
import { createTrafficPanel } from './panels/TrafficPanel.js';
import { createEditPanel } from './panels/EditPanel.js';

/** Ancho del panel lateral de edición (px). */
const EDIT_WIDTH = 340;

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
        this._lastDaemonMsg = '';
        this._holdErrorUntil = 0;
        this._baseWidth = 520;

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
            else if (this._edit?.isOpen())
                this._edit.hide();
        });

        this._settingsChangedId = this._settings.connect('changed', () => {
            this._baseWidth = this._client.panelWidth();
            this._syncShellWidth();
            this._armTimer();
            if (this.menu.isOpen)
                this._refreshAll();
        });
    }

    _projectPath() {
        try {
            return resolveProjectPath(this._settings);
        } catch (_) {
            return (this._settings.get_string('project-path') || '').trim();
        }
    }

    _syncShellWidth() {
        const extra = this._edit?.isOpen() ? EDIT_WIDTH + 12 : 0;
        this._shell.set_width(this._baseWidth + extra);
        if (this._mainCol)
            this._mainCol.set_width(this._baseWidth);
        if (this._edit?.root)
            this._edit.root.set_width(EDIT_WIDTH);
    }

    _buildMenu() {
        this._baseWidth = this._client.panelWidth();

        // Contenedor raíz horizontal: edit | main
        this._shell = new St.BoxLayout({
            style_class: 'tss-shell tss-shell-row',
            x_expand: true,
        });

        this._edit = createEditPanel(this._client);
        this._edit.root.set_width(EDIT_WIDTH);

        this._mainCol = new St.BoxLayout({
            vertical: true,
            style_class: 'tss-main-col',
            x_expand: true,
        });
        this._mainCol.set_width(this._baseWidth);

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
        this._header.onVaultUnlock = async (master, confirm, onError) => {
            try {
                await this._client.unlockVault(master, confirm);
                this._header.hideVaultForm();
                this._header.setApiLine('Vault desbloqueado');
                await this._refreshAll();
            } catch (e) {
                const msg = String(e.message || e);
                onError?.(msg);
                this._header.setApiLine(msg);
            }
        };
        this._header.onVaultLock = async () => {
            try {
                await this._client.lockVault();
                this._header.hideVaultForm();
                this._header.setApiLine('Vault bloqueado');
                await this._refreshAll();
            } catch (e) {
                this._header.setApiLine(String(e.message || e));
            }
        };

        this._tunnels.onToggle = async id => {
            try {
                await this._client.toggle(id);
            } catch (e) {
                this._header.setApiLine(String(e.message || e));
            }
            this._refreshAll();
        };
        this._tunnels.onSelect = tunnel => {
            // Log en la columna principal; no cierra el editor lateral.
            this._traffic.show(tunnel).catch(e => {
                this._header.setApiLine(String(e.message || e));
            });
        };
        this._tunnels.onEdit = tunnel => {
            this._edit.show(tunnel);
            this._syncShellWidth();
        };
        this._edit.onSaved = () => {
            this._header.setApiLine('Túnel guardado en tunnels.yaml');
            this._syncShellWidth();
            this._refreshAll();
        };
        this._edit.onClose = () => {
            this._syncShellWidth();
        };

        this._mainCol.add_child(this._header.root);
        this._mainCol.add_child(this._tunnels.root);
        this._mainCol.add_child(this._traffic.root);

        // Edit a la izquierda; main a la derecha.
        this._shell.add_child(this._edit.root);
        this._shell.add_child(this._mainCol);
        this._syncShellWidth();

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
        this._lastDaemonMsg = `${subcommand} daemon…`;
        this._header.setApiLine(this._lastDaemonMsg);
        try {
            const result = await runDaemonScript(
                this._projectPath(),
                subcommand,
                180000,
                this._settings,
            );
            if (subcommand === 'start' || subcommand === 'restart') {
                this._header.setApiLine('Esperando API…');
                await waitForApi(this._client, 45000);
                this._lastDaemonMsg = 'Daemon online';
            } else {
                this._lastDaemonMsg = (result.stdout || '')
                    .split('\n').filter(Boolean).pop() ||
                    `daemon.sh ${subcommand} OK`;
            }
            this._header.setApiLine(this._lastDaemonMsg);
            await this._refreshAll();
        } catch (e) {
            this._lastDaemonMsg = String(e.message || e);
            this._header.setApiLine(this._lastDaemonMsg);
            this._holdErrorUntil = GLib.get_monotonic_time() + 8 * 1000 * 1000;
        } finally {
            this._daemonBusy = false;
            this._header.setDaemonBusy(false);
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
        if (this._busy || this._daemonBusy)
            return;
        this._busy = true;
        try {
            const data = await this._client.getTunnels();
            const summary = summaryFromCounts(data.counts);
            this._setDot(summary.kind);

            if (!quiet) {
                this._header.setOnline(true, this._client.baseUrl());
                this._header.setSummary(summary.text, summary.kind);
                if (data.vault)
                    this._header.setVaultStatus(data.vault);
                this._edit?.setVaultStatus?.(data.vault || null);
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
                const holding = this._holdErrorUntil &&
                    GLib.get_monotonic_time() < this._holdErrorUntil;
                this._header.setOnline(
                    false,
                    holding ? this._lastDaemonMsg : String(e.message || e),
                );
                this._tunnels.setError(
                    'Daemon offline. Usa ▶ Start (o configura Ruta del proyecto en Preferencias).'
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
