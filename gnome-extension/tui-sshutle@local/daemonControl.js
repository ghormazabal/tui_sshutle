/**
 * daemonControl.js — Arranca/detiene el contenedor vía ./daemon.sh en el host.
 *
 * La extensión GNOME no habla con el Docker socket directamente: ejecuta el
 * script del repo (mismo que usas en terminal) con Gio.Subprocess.
 * La ruta del proyecto se configura en preferencias (project-path).
 */

import GLib from 'gi://GLib';
import Gio from 'gi://Gio';

/**
 * Ejecuta ``daemon.sh <subcommand>`` en projectPath.
 * @param {string} projectPath  Directorio del repo (contiene daemon.sh)
 * @param {'start'|'stop'|'restart'|'status'} subcommand
 * @param {number} timeoutMs
 * @returns {Promise<{ok: boolean, stdout: string, stderr: string}>}
 */
export function runDaemonScript(projectPath, subcommand, timeoutMs = 180000) {
    return new Promise((resolve, reject) => {
        const root = (projectPath || '').trim();
        if (!root) {
            reject(new Error('Configura project-path en preferencias de la extensión'));
            return;
        }

        const script = GLib.build_filenamev([root, 'daemon.sh']);
        if (!GLib.file_test(script, GLib.FileTest.IS_EXECUTABLE) &&
            !GLib.file_test(script, GLib.FileTest.EXISTS)) {
            reject(new Error(`No se encuentra daemon.sh en ${root}`));
            return;
        }

        let proc;
        try {
            proc = Gio.Subprocess.new(
                ['bash', script, subcommand],
                Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE
            );
        } catch (e) {
            reject(e);
            return;
        }

        let done = false;
        const finish = (err, result) => {
            if (done)
                return;
            done = true;
            if (timeoutId)
                GLib.source_remove(timeoutId);
            if (err)
                reject(err);
            else
                resolve(result);
        };

        const timeoutId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, timeoutMs, () => {
            try {
                proc.force_exit();
            } catch (_) {}
            finish(new Error(`Timeout (${timeoutMs}ms) en daemon.sh ${subcommand}`));
            return GLib.SOURCE_REMOVE;
        });

        proc.communicate_utf8_async(null, null, (source, res) => {
            try {
                const [, stdout, stderr] = source.communicate_utf8_finish(res);
                const status = source.get_exit_status();
                const out = (stdout || '').trim();
                const err = (stderr || '').trim();
                if (status !== 0) {
                    finish(new Error(err || out || `daemon.sh ${subcommand} exit ${status}`));
                    return;
                }
                finish(null, { ok: true, stdout: out, stderr: err });
            } catch (e) {
                finish(e);
            }
        });
    });
}
