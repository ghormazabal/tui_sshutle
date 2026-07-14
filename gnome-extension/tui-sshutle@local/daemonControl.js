/**
 * daemonControl.js — Arranca/detiene el contenedor vía ./daemon.sh en el host.
 *
 * La extensión GNOME ejecuta el script del repo con Gio.Subprocess.
 * Problemas habituales que aquí se mitigan:
 * - project-path vacío → se buscan rutas típicas bajo $HOME
 * - PATH mínimo de gnome-shell → se fuerza /usr/bin:/bin
 * - cwd incorrecto → SubprocessLauncher con set_cwd(proyecto)
 */

import GLib from 'gi://GLib';
import Gio from 'gi://Gio';

/**
 * Candidatos si el usuario no configuró project-path.
 * Solo se usa una ruta si existe ``daemon.sh`` ahí.
 */
function candidateRoots() {
    const home = GLib.get_home_dir();
    return [
        GLib.build_filenamev([home, 'Github', 'tui_sshutle']),
        GLib.build_filenamev([home, 'github', 'tui_sshutle']),
        GLib.build_filenamev([home, 'Projects', 'tui_sshutle']),
        GLib.build_filenamev([home, 'projects', 'tui_sshutle']),
        GLib.build_filenamev([home, 'proyectos', 'tui_sshutle']),
        GLib.build_filenamev([home, 'src', 'tui_sshutle']),
        GLib.build_filenamev([home, 'code', 'tui_sshutle']),
    ];
}

function hasDaemonScript(root) {
    if (!root)
        return false;
    const script = GLib.build_filenamev([root, 'daemon.sh']);
    return GLib.file_test(script, GLib.FileTest.EXISTS);
}

/**
 * Resuelve el directorio del repo.
 * @param {imports.gi.Gio.Settings|null} settings
 * @returns {string}
 */
export function resolveProjectPath(settings) {
    const configured = settings
        ? (settings.get_string('project-path') || '').trim()
        : '';
    if (hasDaemonScript(configured))
        return configured;

    for (const root of candidateRoots()) {
        if (hasDaemonScript(root)) {
            // Persistir para la próxima vez (y para Preferencias).
            try {
                if (settings && configured !== root)
                    settings.set_string('project-path', root);
            } catch (_) {}
            return root;
        }
    }

    throw new Error(
        'No se encontró daemon.sh. En Preferencias de la extensión define ' +
        '«Ruta del proyecto» (carpeta del repo, p.ej. …/tui_sshutle).'
    );
}

/**
 * Ejecuta ``daemon.sh <subcommand>`` con cwd y PATH adecuados para GNOME Shell.
 * @param {string|null} projectPath
 * @param {'start'|'stop'|'restart'|'status'} subcommand
 * @param {number} timeoutMs
 * @param {imports.gi.Gio.Settings|null} settings
 */
export function runDaemonScript(projectPath, subcommand, timeoutMs = 180000, settings = null) {
    return new Promise((resolve, reject) => {
        let root;
        try {
            root = (projectPath || '').trim() || resolveProjectPath(settings);
            if (!hasDaemonScript(root))
                root = resolveProjectPath(settings);
        } catch (e) {
            reject(e);
            return;
        }

        const script = GLib.build_filenamev([root, 'daemon.sh']);
        const launcher = new Gio.SubprocessLauncher({
            flags: Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE,
        });
        launcher.set_cwd(root);
        // gnome-shell a menudo tiene un PATH mínimo; docker vive en /usr/bin.
        const path = GLib.getenv('PATH') || '';
        const enriched = ['/usr/local/bin', '/usr/bin', '/bin', path]
            .filter(Boolean)
            .join(':');
        launcher.setenv('PATH', enriched, true);
        launcher.setenv('HOME', GLib.get_home_dir(), true);
        launcher.setenv('LANG', GLib.getenv('LANG') || 'C.UTF-8', true);

        let proc;
        try {
            // bash + script absoluto: BASH_SOURCE resuelve bien el cd interno.
            proc = launcher.spawnv(['/bin/bash', script, subcommand]);
        } catch (e) {
            reject(new Error(`No se pudo lanzar daemon.sh: ${e.message || e}`));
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
                    finish(new Error(
                        err || out || `daemon.sh ${subcommand} exit ${status}`
                    ));
                    return;
                }
                finish(null, { ok: true, stdout: out, stderr: err, projectPath: root });
            } catch (e) {
                finish(e);
            }
        });
    });
}

/**
 * Espera a que la API responda /api/health (tras start).
 * @param {import('./apiClient.js').ApiClient} client
 * @param {number} maxWaitMs
 */
export async function waitForApi(client, maxWaitMs = 45000) {
    const started = GLib.get_monotonic_time();
    const deadline = started + maxWaitMs * 1000; // µs
    let lastErr = 'timeout';
    while (GLib.get_monotonic_time() < deadline) {
        try {
            const h = await client.health();
            if (h && h.ok)
                return h;
        } catch (e) {
            lastErr = String(e.message || e);
        }
        await sleepMs(1000);
    }
    throw new Error(`API no respondió a tiempo: ${lastErr}`);
}

function sleepMs(ms) {
    return new Promise(resolve => {
        GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            resolve();
            return GLib.SOURCE_REMOVE;
        });
    });
}
