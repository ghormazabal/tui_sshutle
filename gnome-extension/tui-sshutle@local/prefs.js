/**
 * prefs.js — Preferencias de la extensión (URL API, token, refresco, ancho).
 * GNOME Shell 46+: Adw + Gtk 4 vía ExtensionPreferences.
 */

import Adw from 'gi://Adw';
import Gtk from 'gi://Gtk';
import Gio from 'gi://Gio';

import { ExtensionPreferences, gettext as _ } from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

export default class TuiSshuttlePreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const settings = this.getSettings();

        const page = new Adw.PreferencesPage({
            title: _('General'),
            icon_name: 'preferences-system-symbolic',
        });
        window.add(page);

        const group = new Adw.PreferencesGroup({
            title: _('Daemon API'),
            description: _('Debe coincidir con el contenedor levantado por ./daemon.sh'),
        });
        page.add(group);

        group.add(this._stringRow(settings, 'api-base-url', _('URL base'), _('Ej. http://127.0.0.1:18765')));
        group.add(this._stringRow(settings, 'api-token', _('Token'), _('Vacío si TUI_SSHUTLE_API_TOKEN no está definido')));
        group.add(this._stringRow(
            settings,
            'project-path',
            _('Ruta del proyecto'),
            _('Directorio con daemon.sh (botones Start/Stop)')
        ));

        const ui = new Adw.PreferencesGroup({ title: _('Panel') });
        page.add(ui);
        ui.add(this._spinRow(settings, 'refresh-seconds', _('Refresco (s)'), 1, 60, 1));
        ui.add(this._spinRow(settings, 'panel-width', _('Ancho (px)'), 360, 900, 10));
    }

    _stringRow(settings, key, title, subtitle) {
        const row = new Adw.EntryRow({ title });
        if (subtitle)
            row.subtitle = subtitle;
        row.set_text(settings.get_string(key));
        row.connect('notify::text', () => {
            const value = row.get_text();
            if (settings.get_string(key) !== value)
                settings.set_string(key, value);
        });
        return row;
    }

    _spinRow(settings, key, title, min, max, step) {
        const row = new Adw.SpinRow({
            title,
            adjustment: new Gtk.Adjustment({
                lower: min,
                upper: max,
                step_increment: step,
                page_increment: step * 5,
                value: settings.get_int(key),
            }),
        });
        settings.bind(key, row, 'value', Gio.SettingsBindFlags.DEFAULT);
        return row;
    }
}
