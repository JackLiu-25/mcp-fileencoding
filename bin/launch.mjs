#!/usr/bin/env node
/**
 * Launch the Python fileencoding MCP server with inherited stdio.
 *
 * Python discovery order:
 *   1. FILEENCODING_PYTHON
 *   2. a .venv inside the package
 *   3. a managed venv under $DSH_HOME/cache (or ~/.dsh/cache)
 *   4. python / py -3 / python3 on PATH
 *   5. uv run --with mcp --with charset-normalizer
 *   6. create the managed venv and pip install requirements.txt
 */

import { spawn, spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, readFileSync } from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const PACKAGE_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const SERVER = path.join(PACKAGE_DIR, 'src', 'server.py')
const REQUIREMENTS = path.join(PACKAGE_DIR, 'requirements.txt')
const PROBE_CODE = 'import mcp, charset_normalizer'
const IS_WINDOWS = process.platform === 'win32'

function log(message) {
  // stdout is the MCP wire; diagnostics must stay on stderr.
  process.stderr.write(`[mcp-fileencoding] ${message}\n`)
}

function canImportDependencies(command, args = []) {
  const result = spawnSync(command, [...args, '-c', PROBE_CODE], {
    encoding: 'utf8',
    windowsHide: true,
    timeout: 20000,
  })
  return result.status === 0
}

function managedVenvPaths() {
  const cacheRoot = process.env.DSH_HOME
    ? path.join(process.env.DSH_HOME, 'cache')
    : path.join(os.homedir(), '.dsh', 'cache')
  const venvDir = process.env.FILEENCODING_VENV || path.join(cacheRoot, 'mcp-fileencoding-venv')
  const python = IS_WINDOWS
    ? path.join(venvDir, 'Scripts', 'python.exe')
    : path.join(venvDir, 'bin', 'python')
  return { cacheRoot, venvDir, python }
}

function findWorkingPython() {
  const candidates = []
  const pushCandidate = (command, args = []) => {
    candidates.push({ command, args })
  }

  if (process.env.FILEENCODING_PYTHON) {
    pushCandidate(process.env.FILEENCODING_PYTHON)
  }

  pushCandidate(IS_WINDOWS
    ? path.join(PACKAGE_DIR, '.venv', 'Scripts', 'python.exe')
    : path.join(PACKAGE_DIR, '.venv', 'bin', 'python'))

  const managed = managedVenvPaths()
  pushCandidate(managed.python)

  if (IS_WINDOWS) {
    pushCandidate('python')
    pushCandidate('py', ['-3'])
    pushCandidate('python3')
  } else {
    pushCandidate('python3')
    pushCandidate('python')
  }

  for (const { command, args } of candidates) {
    if (command.includes(path.sep) && !existsSync(command)) {
      continue
    }
    if (canImportDependencies(command, args)) {
      return { command, args }
    }
  }
  return null
}

function findUv() {
  const result = spawnSync('uv', ['--version'], {
    encoding: 'utf8',
    windowsHide: true,
    timeout: 10000,
  })
  return result.status === 0 ? 'uv' : null
}

function uvWithArgs() {
  return readFileSync(REQUIREMENTS, 'utf8')
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line.length > 0 && !line.startsWith('#'))
    .flatMap((requirement) => ['--with', requirement])
}

function findBootstrapPython() {
  const candidates = IS_WINDOWS
    ? [
        ['python', []],
        ['py', ['-3']],
        ['python3', []],
      ]
    : [
        ['python3', []],
        ['python', []],
      ]
  for (const [command, args] of candidates) {
    const result = spawnSync(command, [...args, '-c', 'import venv, pip'], {
      encoding: 'utf8',
      windowsHide: true,
      timeout: 20000,
    })
    if (result.status === 0) {
      return { command, args }
    }
  }
  return null
}

function ensureManagedVenv() {
  if (process.env.FILEENCODING_AUTO_INSTALL === '0') {
    return null
  }
  const managed = managedVenvPaths()
  if (existsSync(managed.python) && canImportDependencies(managed.python)) {
    return { command: managed.python, args: [] }
  }
  const base = findBootstrapPython()
  if (!base) {
    return null
  }

  log(`creating a Python virtual environment at ${managed.venvDir}`)
  mkdirSync(managed.cacheRoot, { recursive: true })
  const created = spawnSync(base.command, [...base.args, '-m', 'venv', managed.venvDir], {
    stdio: ['ignore', 'ignore', 'inherit'],
    windowsHide: true,
  })
  if (created.status !== 0 || !existsSync(managed.python)) {
    log('failed to create the managed virtual environment')
    return null
  }

  log('installing requirements (mcp, charset-normalizer)')
  const installed = spawnSync(
    managed.python,
    ['-m', 'pip', 'install', '--disable-pip-version-check', '-r', REQUIREMENTS],
    {
      stdio: ['ignore', 'ignore', 'inherit'],
      windowsHide: true,
    },
  )
  if (installed.status !== 0 || !canImportDependencies(managed.python)) {
    log('failed to install the Python dependencies into the managed virtual environment')
    return null
  }
  return { command: managed.python, args: [] }
}

function runChild(command, args) {
  const child = spawn(command, args, {
    stdio: 'inherit',
    windowsHide: true,
    cwd: PACKAGE_DIR,
  })
  child.on('error', (error) => {
    log(`failed to start ${command}: ${error.message}`)
    process.exit(1)
  })
  child.on('exit', (code, signal) => {
    process.exit(code ?? (signal ? 1 : 0))
  })
  for (const signal of ['SIGINT', 'SIGTERM']) {
    process.on(signal, () => {
      try {
        child.kill(signal)
      } catch {
        // The child may already have exited.
      }
    })
  }
}

const python = findWorkingPython()
if (python) {
  runChild(python.command, [...python.args, SERVER])
} else if (findUv()) {
  log('launching through uv')
  runChild('uv', [
    'run',
    '--no-project',
    ...uvWithArgs(),
    'python',
    SERVER,
  ])
} else {
  const managed = ensureManagedVenv()
  if (managed) {
    runChild(managed.command, [...managed.args, SERVER])
  } else {
    log(
      'no usable Python environment found. Install Python 3.10+ with pip (or uv), ' +
      'or set FILEENCODING_PYTHON to a Python executable that has requirements.txt installed.',
    )
    process.exit(1)
  }
}
