import { expect, test } from 'vitest'
import {
  describeEdge,
  focusTarget,
  localPlaylist,
  move,
  readSelection,
  usedSources,
} from './playlist'

const song = (name: string) => new File(['a'], name)

test('local matching keeps duplicate occurrences and ignores metadata and directories', () => {
  const list = localPlaylist(
    [song('Élan.wav'), song('b.FLAC')],
    '\uFEFF#EXTM3U\r\n#EXTINF:4,Title\r\nC:\\mix\\e\u0301lan.wav\r\n../b.flac\nÉlan.wav',
  )
  expect(list.entries.map((e) => e.source)).toEqual([0, 1, 0])
  expect(new Set(list.entries.map((e) => e.id)).size).toBe(3)
  expect(list.entries[0].name).toBe('e\u0301lan.wav')
})

test('never guesses missing, ambiguous or remote entries', () => {
  const list = localPlaylist(
    [song('a.mp3'), song('A.mp3')],
    'a.mp3\nmissing.wav\nhttps://example.org/a.mp3\n\\\\server\\a.mp3',
  )
  expect(list.entries.map((e) => e.issue)).toEqual(['ambiguous', 'missing', 'remote', 'remote'])
  expect(list.entries.every((e) => e.source === null)).toBe(true)
  expect(list.entries[0].matches).toEqual([0, 1])
})

test('the active locks constrain moves at both ends', () => {
  const list = localPlaylist(['a', 'b', 'c'].map(song))
  expect(move(list, 1, 2)).toBe(list)
  const open = { ...list, preserve: false, lockFirst: true }
  expect(move(open, 0, 1)).toBe(open)
  expect(move(open, 1, 0)).toBe(open)
  expect(move(open, 1, 2).entries.map((e) => e.id)).toEqual([0, 2, 1])
  expect(move(open, 1, 3)).toBe(open)
})

test('selection reads a local manifest, rejects multiple manifests and empty playlists', async () => {
  const m = new File(['a.mp3\na.mp3'], 'mix.M3U8')
  const list = await readSelection([m, song('a.mp3')])
  expect(list.entries.map((e) => e.source)).toEqual([0, 0])
  await expect(readSelection([m, m])).rejects.toThrow(/one playlist/)
  expect(() => localPlaylist([], '#EXTM3U\n')).toThrow(/two/)
})

test('keyboard browsing stops at both ends and leaves Enter to the button', () => {
  expect(focusTarget('ArrowUp', 0, 4)).toBe(0)
  expect(focusTarget('ArrowDown', 3, 4)).toBe(3)
  expect(focusTarget('ArrowLeft', 2, 4)).toBe(1)
  expect(focusTarget('ArrowRight', 2, 4)).toBe(3)
  expect(focusTarget('Home', 2, 4)).toBe(0)
  expect(focusTarget('End', 2, 4)).toBe(3)
  expect(focusTarget('Enter', 2, 4)).toBeUndefined()
})

test('transition labels preserve occurrence order and source status ignores unused files', () => {
  const list = localPlaylist(['a', 'b', 'c'].map(song), 'c\na\nc')
  expect(usedSources(list)).toEqual([0, 2])
  expect(describeEdge(list, 0)).toBe('c → a')
  expect(describeEdge(list, 1)).toBe('a → c')
})
