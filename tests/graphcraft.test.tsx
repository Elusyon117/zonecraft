import { expect, test } from 'claude-code/testing'

import { feedConflicts, feedCrash } from '../hooks/graphcraft'

// What zonecraft leaves for graphcraft-memory: only when its folder exists, and crashes newest first. The module
// only touches env, fs and ui.log, so a plain stand-in for those is enough here.
const FEEDS = 'C:/Users/me/.claude/graphcraft-memory/feeds/zonecraft'
const REPORT = { atMs: 1, sources: [], mods: [], conflicts: [], errors: [] }
const CRASH = { atMs: 5, path: 'x.log', message: 'boom', stack: [], family: 'Post-process AnimBP reinit', advice: 'animation.md' }

function fake(hasGraphcraft: boolean) {
  const files: Record<string, string> = { 'C:/mods/Campfires/mod.json': '{"name": "Campfires"}' }
  const engine = {
    env: { get: async (name: string) => (name === 'USERPROFILE' ? 'C:/Users/me' : undefined) },
    fs: {
      exists: async (path: string) => hasGraphcraft && path === 'C:/Users/me/.claude/graphcraft-memory',
      read: async (path: string) => {
        if (!(path in files)) throw new Error('no such file')
        return files[path]
      },
      write: async (path: string, content: string) => void (files[path] = content),
    },
    ui: { log: () => undefined },
  }
  return { files, $: engine as never }
}

test('nothing is written without graphcraft-memory', async () => {
  const { files, $ } = fake(false)
  await feedConflicts($, REPORT as never)
  await feedCrash($, CRASH, 'C:/mods/Campfires')
  expect(Object.keys(files)).toEqual(['C:/mods/Campfires/mod.json'])
})

test('the report and each crash land in the feeds folder', async () => {
  const { files, $ } = fake(true)
  await feedConflicts($, REPORT as never)
  expect(JSON.parse(files[`${FEEDS}/conflicts.json`] ?? '{}').atMs).toBe(1)
  await feedCrash($, CRASH, 'C:/mods/Campfires')
  await feedCrash($, { ...CRASH, atMs: 9 }, undefined)
  const kept = JSON.parse(files[`${FEEDS}/crashes.json`] ?? '{}').crashes
  expect(kept.map((c: { atMs: number }) => c.atMs)).toEqual([9, 5])
  expect(kept[1].mod).toBe('Campfires')
})
