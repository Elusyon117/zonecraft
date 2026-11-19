// What zonecraft leaves for graphcraft-memory, the knowledge-graph memory mod, when it is installed: the last conflict
// report and recent crashes, as files in <config>/graphcraft-memory/feeds/zonecraft/. graphcraft-memory reads them at
// its next session start through graphcraft/feeder.json and graphcraft/adapter.py, so "it crashed at the campfire"
// brings back the crash family, who else overrides that asset and where the advice is. Without graphcraft-memory
// (no graphcraft-memory folder) nothing is written. zonecraft never reads anything back.
import type { EngineInterface as Engine } from 'claude-code'

import type { ConflictReport, CrashInfo } from '../types'
import { join, modJson, slash } from './data'

const CRASHES_KEPT = 50

async function feedDir($: Engine): Promise<string | undefined> {
  const config = (await $.env.get('CLAUDE_CONFIG_DIR'))
    ?? join((await $.env.get('USERPROFILE')) ?? (await $.env.get('HOME')) ?? '~', '.claude')
  const base = join(config, 'graphcraft-memory')
  return (await $.fs.exists(base)) ? join(base, 'feeds', 'zonecraft') : undefined
}

async function write($: Engine, file: string, value: unknown): Promise<void> {
  try {
    const dir = await feedDir($)
    if (dir) await $.fs.write(join(dir, file), JSON.stringify(value))
  } catch (err) {
    $.ui.log(`zonecraft: could not leave ${file} for graphcraft-memory: ${String(err).slice(0, 200)}`, { to: 'debug' })
  }
}

export async function feedConflicts($: Engine, report: ConflictReport): Promise<void> {
  await write($, 'conflicts.json', report)
}

/** Adds one crash, with the mod being worked on when it happened, to the newest-first list. */
export async function feedCrash($: Engine, crash: CrashInfo, modRoot: string | undefined): Promise<void> {
  const dir = await feedDir($).catch(() => undefined)
  if (!dir) return
  let kept: unknown[] = []
  try {
    const old = JSON.parse(await $.fs.read(join(dir, 'crashes.json'))) as { crashes?: unknown[] }
    if (Array.isArray(old.crashes)) kept = old.crashes
  } catch {
    // first crash, or an unreadable file: start over
  }
  let mod = ''
  if (modRoot) {
    const json = await modJson($, modRoot).catch(() => ({}) as Record<string, unknown>)
    mod = typeof json.name === 'string' && json.name ? json.name : slash(modRoot).split('/').pop() ?? ''
  }
  const entry = { atMs: crash.atMs, family: crash.family, advice: crash.advice, message: crash.message, mod }
  await write($, 'crashes.json', { crashes: [entry, ...kept].slice(0, CRASHES_KEPT) })
}
