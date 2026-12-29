import assert from 'node:assert/strict'
import { spawn, spawnSync } from 'node:child_process'
import { existsSync } from 'node:fs'
import { readFile } from 'node:fs/promises'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

const PACKAGE_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')

test('package declares a DSH bundle with metadata and an original icon', async () => {
  const pkg = JSON.parse(await readFile(path.join(PACKAGE_DIR, 'package.json'), 'utf8'))
  assert.equal(pkg.type, 'module')
  assert.equal(pkg.dsh?.bundle?.patch, './cordis.patch.yml')
  assert.match(pkg.engines?.dsh ?? '', /0\.4\.0-rc\.1/)
  assert.ok(pkg.exports?.['./locale/*.json'])
  assert.ok(pkg.exports?.['./icon'])
  assert.ok(existsSync(path.join(PACKAGE_DIR, pkg.icon)))
  assert.ok(existsSync(path.join(PACKAGE_DIR, 'LICENSE')))
  assert.ok(pkg.files?.includes('LICENSE'))
  for (const locale of ['en.json', 'zh.json']) {
    const meta = JSON.parse(await readFile(path.join(PACKAGE_DIR, 'locale', locale), 'utf8'))
    assert.ok(meta.meta?.title)
    assert.ok(meta.meta?.description)
  }
  const patch = await readFile(path.join(PACKAGE_DIR, 'cordis.patch.yml'), 'utf8')
  assert.match(patch, /dsh-mcp-fileencoding/)
})

function findPythonForTest() {
  const candidates = [
    process.env.FILEENCODING_PYTHON,
    process.platform === 'win32'
      ? path.join(PACKAGE_DIR, '.venv', 'Scripts', 'python.exe')
      : path.join(PACKAGE_DIR, '.venv', 'bin', 'python'),
    'python',
    'python3',
  ].filter(Boolean)
  return candidates.find((command) => {
    if (command.includes(path.sep) && !existsSync(command)) return false
    return spawnSync(command, ['-c', 'import mcp, charset_normalizer'], {
      stdio: 'ignore',
      windowsHide: true,
      timeout: 20000,
    }).status === 0
  })
}

const PYTHON_FOR_TEST = findPythonForTest()
const UV_FOR_TEST = spawnSync('uv', ['--version'], {
  stdio: 'ignore',
  windowsHide: true,
  timeout: 10000,
}).status === 0

test('launcher serves MCP over stdio and lists the encoding tools', { skip: !PYTHON_FOR_TEST && !UV_FOR_TEST && 'no Python with mcp installed and no uv' }, async () => {
  const env = { ...process.env, ELECTRON_RUN_AS_NODE: '1' }
  if (PYTHON_FOR_TEST) {
    env.FILEENCODING_PYTHON = PYTHON_FOR_TEST
  } else {
    delete env.FILEENCODING_PYTHON
  }
  const child = spawn(process.execPath, [path.join(PACKAGE_DIR, 'bin', 'launch.mjs')], {
    cwd: PACKAGE_DIR,
    env,
    stdio: ['pipe', 'pipe', 'pipe'],
  })
  let buffer = ''
  const messages = []
  const waiters = new Set()
  child.stdout.setEncoding('utf8')
  child.stdout.on('data', (chunk) => {
    buffer += chunk
    let index
    while ((index = buffer.indexOf('\n')) >= 0) {
      const line = buffer.slice(0, index).trim()
      buffer = buffer.slice(index + 1)
      if (!line) continue
      let message
      try {
        message = JSON.parse(line)
      } catch {
        continue
      }
      messages.push(message)
      for (const waiter of [...waiters]) {
        waiter()
      }
    }
  })
  const send = (message) => child.stdin.write(`${JSON.stringify(message)}\n`)
  const waitForId = (id) => new Promise((resolve, reject) => {
    const check = () => {
      const found = messages.find((message) => message.id === id)
      if (found) {
        clearTimeout(timeout)
        waiters.delete(check)
        resolve(found)
      }
    }
    const timeout = setTimeout(() => {
      waiters.delete(check)
      reject(new Error(`timed out waiting for message ${id}`))
    }, 20000)
    waiters.add(check)
    check()
  })
  try {
    send({
      jsonrpc: '2.0',
      id: 1,
      method: 'initialize',
      params: {
        protocolVersion: '2025-06-18',
        capabilities: {},
        clientInfo: { name: 'dsh-plugin-test', version: '0.0.0' },
      },
    })
    const initialized = await waitForId(1)
    assert.ok(initialized.result?.serverInfo?.name)
    send({ jsonrpc: '2.0', method: 'notifications/initialized' })
    send({ jsonrpc: '2.0', id: 2, method: 'tools/list', params: {} })
    const listed = await waitForId(2)
    const names = listed.result.tools.map((tool) => tool.name)
    assert.ok(names.includes('read_file_with_encoding'))
    assert.ok(names.includes('edit_file_with_encoding'))
    assert.ok(names.includes('write_file_with_encoding'))
  } finally {
    child.kill()
  }
})
