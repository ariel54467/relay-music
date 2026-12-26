import { useEffect, useRef, useState } from 'react'
import { HardDrive, Trash2, X } from 'lucide-react'
import { cancelJob, getSessions, removeSession, type Library, type Session } from './audio'
import { deleteRatings } from './feedback'

function mib(bytes: number) {
  return (bytes / 1024 ** 2).toFixed(1) + ' MiB'
}

export default function Sessions({
  current,
  onDelete,
  onClose,
}: {
  current?: string
  onDelete: (session: Session) => void
  onClose: () => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [library, setLibrary] = useState<Library>()
  const [confirm, setConfirm] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [deletedRatings, setDeletedRatings] = useState(false)

  useEffect(() => {
    dialog.current?.showModal()
    let disposed = false
    let timer: ReturnType<typeof setTimeout>
    async function refresh() {
      try {
        const data = await getSessions()
        if (disposed) return
        setLibrary(data)
        if (data.sessions.some(active)) timer = setTimeout(refresh, 800)
      } catch {
        if (!disposed) setError('Could not read local sessions. Reopen this window to retry.')
      }
    }
    if (!pending) void refresh()
    return () => {
      disposed = true
      clearTimeout(timer)
    }
  }, [pending])

  async function change(session: Session) {
    setError('')
    setPending(true)
    try {
      if (active(session)) {
        await cancelJob(session.id)
      } else {
        await removeSession(session.id)
        onDelete(session)
      }
      setConfirm('')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to update this session.')
    } finally {
      setPending(false)
    }
  }

  async function clearRatings() {
    setPending(true)
    setError('')
    try {
      await deleteRatings()
      setDeletedRatings(true)
      setConfirm('')
    } catch {
      setError('Could not delete local ratings. Try again.')
    } finally {
      setPending(false)
    }
  }

  return (
    <dialog
      ref={dialog}
      className="sessions panel"
      aria-labelledby="session-title"
      onClose={onClose}
    >
      <div className="row">
        <h2 id="session-title" className="flex items-center gap-2">
          <HardDrive /> Local sessions
        </h2>
        <button aria-label="Close sessions" onClick={() => dialog.current?.close()}>
          <X />
        </button>
      </div>
      {library && (
        <>
          <p className="usage">
            {mib(library.used_bytes)} used
            {library.reserved_bytes > 0 && ' · ' + mib(library.reserved_bytes) + ' reserved'}
            {' of ' + mib(library.limit_bytes)}
          </p>
          <p>
            Deleting an analysis also removes its plans. Saved previews are separate. Your source
            files stay intact.
          </p>
        </>
      )}
      {error && <p role="alert">{error}</p>}
      {!library && !error && <p role="status">Reading local sessions…</p>}
      {library?.sessions.length === 0 && <p className="pt-5">No saved sessions.</p>}
      <ul>
        {library?.sessions.map((session) => {
          const { id, names, status } = session
          return (
            <li key={id} className="row">
              <div className="min-w-0">
                <h3 title={names.join(' → ')}>{names.join(' → ') || 'Playlist plan'}</h3>
                <p>
                  {current === id ? 'Current · ' : session.demo ? 'Demo · ' : ''}
                  {session.kind === 'analysis'
                    ? 'Analysis · '
                    : session.kind === 'export'
                      ? 'Full mix · '
                      : ''}
                  {status} · {mib(session.size_bytes)}
                </p>
              </div>
              {active(session) ? (
                <button
                  disabled={pending || status === 'cancelling'}
                  onClick={() => void change(session)}
                >
                  {status === 'cancelling' ? 'Cancelling…' : 'Cancel job'}
                </button>
              ) : confirm === id ? (
                <div className="flex gap-2">
                  <button disabled={pending} onClick={() => setConfirm('')}>
                    Keep
                  </button>
                  <button
                    className="danger"
                    disabled={pending}
                    onClick={() => void change(session)}
                  >
                    Confirm delete
                  </button>
                </div>
              ) : (
                <button disabled={pending} onClick={() => setConfirm(id)}>
                  <Trash2 /> Delete
                </button>
              )}
            </li>
          )
        })}
      </ul>
      <div className="rating-storage">
        <h3>Blind A/B ratings</h3>
        {deletedRatings ? (
          <p role="status">Local ratings deleted.</p>
        ) : confirm === 'ratings' ? (
          <>
            <p>
              This will permanently remove all local responses for every listener on this server.
            </p>
            <button disabled={pending} onClick={() => setConfirm('')}>
              Keep ratings
            </button>
            <button className="danger" disabled={pending} onClick={() => void clearRatings()}>
              Confirm removal
            </button>
          </>
        ) : (
          <button disabled={pending} onClick={() => setConfirm('ratings')}>
            Remove all ratings
          </button>
        )}
      </div>
    </dialog>
  )
}

function active(session: Session) {
  return ['queued', 'running', 'cancelling'].includes(session.status)
}
