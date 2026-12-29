/**
 * DSH Host plugin: register the bundled fileencoding MCP server.
 *
 * The server itself is the Python program in src/. bin/launch.mjs locates a
 * Python interpreter that has mcp and charset-normalizer available, falling
 * back to uv and then to a plugin-managed virtual environment.
 */

import path from 'node:path'
import { fileURLToPath } from 'node:url'

export const name = 'mcp-fileencoding'

/** The manager owns the MCP lifecycle; the registration ends with this plugin. */
export const inject = ['mcpManager']

const PACKAGE_DIR = path.dirname(fileURLToPath(import.meta.url))
const LAUNCHER = path.join(PACKAGE_DIR, 'bin', 'launch.mjs')

export function apply(ctx) {
  // mcp-client scrubs ambient environment variables; pass only the ones the
  // launcher needs. ELECTRON_RUN_AS_NODE lets process.execPath act as Node in
  // the Desktop app, while a plain Node host ignores it.
  const env = {
    ELECTRON_RUN_AS_NODE: '1',
  }
  if (process.env.DSH_HOME) {
    env.DSH_HOME = process.env.DSH_HOME
    env.UV_CACHE_DIR = path.join(process.env.DSH_HOME, 'cache', 'uv')
  }
  if (process.env.FILEENCODING_PYTHON) {
    env.FILEENCODING_PYTHON = process.env.FILEENCODING_PYTHON
  }
  if (process.env.FILEENCODING_AUTO_INSTALL) {
    env.FILEENCODING_AUTO_INSTALL = process.env.FILEENCODING_AUTO_INSTALL
  }
  if (process.env.FILEENCODING_VENV) {
    env.FILEENCODING_VENV = process.env.FILEENCODING_VENV
  }

  ctx.mcpManager.register('fileencoding', {
    transport: 'stdio',
    command: process.execPath,
    args: [LAUNCHER],
    cwd: PACKAGE_DIR,
    env,
    // First launch may resolve or install Python packages.
    startupTimeoutMs: 180000,
  })
}
