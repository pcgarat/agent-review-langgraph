import { App } from 'antd'
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'

import { api, ApiError } from '@/api/client'
import type { ConfigDocument, StackEnv } from '@/api/types'
import { menuOf, rowsFrom, type MenuId, type ParameterRow, type SectionId } from '@/config/catalog'
import { rememberSection } from '@/config/navMemory'
import {
  changedNames,
  documentValue,
  draftOf,
  localIssue,
  savePayload,
  seedForm,
  type Draft,
  type DraftValue,
  type FormState,
} from '@/config/draft'
import { exampleDocument } from '@/config/fixture'
import { describeSaveFailure, rejectedField, withStackSaved, type SaveFailure } from '@/config/failures'
import { readStoredSection, storeSection } from '@/config/sectionMemory'
import {
  clearStackDraft,
  resetStackDraft,
  restoreStack,
  setStackEnv,
  stackChanges,
  stackValues,
  useStackDraft,
  type StackChange,
} from '@/config/stackDraft'
import { refreshPending } from '@/restart/pending'
import { useSession } from '@/session/session'

interface EditedForm {
  revision: number
  values: Draft
  dirty: boolean
}

/**
 * ¿Manda el borrador sobre el documento leído?
 *
 * Uno con cambios manda mientras no haya una revisión más nueva. Lo recién
 * publicado solo manda hasta que la relectura trae su revisión: a partir de ahí se
 * pinta el documento. Si no, un dial documento publicado como YAML seguiría
 * enseñando ese texto, distinto del JSON del documento, y contaría como cambio
 * pendiente para siempre.
 */
function draftWins(edited: EditedForm | null, revision: number): edited is EditedForm {
  if (edited === null) return false
  return edited.dirty ? edited.revision >= revision : edited.revision > revision
}

interface WorkspaceValue {
  mode: 'live' | 'example'
  status: 'loading' | 'ready' | 'error'
  loadError: string | null
  document: ConfigDocument | null
  rows: ParameterRow[]
  values: Draft
  changes: string[]
  /** Lo de `data/stack.env` sin publicar (el proveedor y su token). */
  stackChanges: StackChange[]
  /** Diales y `data/stack.env`: lo que lista el panel de cambios. */
  pendingCount: number
  publishing: boolean
  failure: SaveFailure | null
  section: SectionId
  menu: MenuId
  query: string
  attempted: boolean
  touched: ReadonlySet<string>
  canPublish: boolean
  setSection: (section: SectionId) => void
  /** Pestaña visible cuando todavía no tiene secciones. */
  showMenu: (menu: MenuId) => void
  setQuery: (query: string) => void
  update: (name: string, value: DraftValue) => void
  /** Vuelve el campo a lo publicado. */
  restore: (name: string) => void
  /** Deshace una fila de `data/stack.env`. */
  restoreStack: (name: string) => void
  /** Pone en el campo el default del código. No publica. */
  toFactory: (name: string) => void
  touch: (name: string) => void
  issue: (row: ParameterRow) => string | null
  discard: () => void
  publish: () => void
  reload: () => void
}

const WorkspaceContext = createContext<WorkspaceValue | null>(null)

export function WorkspaceProvider({ mode, children }: { mode: 'live' | 'example'; children: ReactNode }) {
  const { message } = App.useApp()
  const { isOperador } = useSession()
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>(mode === 'example' ? 'ready' : 'loading')
  const [loadError, setLoadError] = useState<string | null>(null)
  const [document, setDocument] = useState<ConfigDocument | null>(mode === 'example' ? exampleDocument : null)
  const [edited, setEdited] = useState<EditedForm | null>(null)
  const [publishing, setPublishing] = useState(false)
  const [failure, setFailure] = useState<SaveFailure | null>(null)
  const [section, setSectionState] = useState<SectionId>(readStoredSection)
  const [menu, setMenuState] = useState<MenuId>(() => menuOf(readStoredSection()))
  const setSection = useCallback((next: SectionId) => {
    setSectionState(next)
    setMenuState(menuOf(next))
    storeSection(next)
    rememberSection(next)
  }, [])
  const showMenu = useCallback((next: MenuId) => {
    setMenuState((current) => (current === next ? current : next))
  }, [])
  const [query, setQuery] = useState('')
  const [attempted, setAttempted] = useState(false)
  const [touched, setTouched] = useState<ReadonlySet<string>>(new Set())
  /** Dial y mensaje del último `400` con `field`: se pinta en su fila. */
  const [rejected, setRejected] = useState<{ name: string; message: string } | null>(null)

  const rows = useMemo(() => (document === null ? [] : rowsFrom(document.initial)), [document])

  const load = useCallback(async () => {
    if (mode === 'example') {
      setDocument(exampleDocument)
      setStatus('ready')
      setLoadError(null)
      return
    }
    setStatus((current) => (current === 'ready' ? 'ready' : 'loading'))
    try {
      const next = await api.get<ConfigDocument>('/api/config')
      setDocument(next)
      setStatus('ready')
      setLoadError(null)
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        setLoadError('La sesión ya no vale. Vuelve a entrar.')
      } else {
        setLoadError('No se pudo leer la configuración.')
      }
      setStatus((current) => (current === 'ready' ? 'ready' : 'error'))
    }
  }, [mode])

  useEffect(() => {
    if (mode === 'live') void load()
  }, [load, mode])

  const values = useMemo(() => {
    if (document === null) return {}
    if (draftWins(edited, document.revision)) return edited.values
    return seedForm(document, rows).values
  }, [document, edited, rows])

  const changes = useMemo(() => {
    if (document === null) return []
    if (edited !== null && !edited.dirty) return []
    return changedNames({ revision: document.revision, values }, document, rows)
  }, [document, edited, rows, values])

  const stackDraft = useStackDraft()
  const pendingStack = useMemo(() => stackChanges(stackDraft), [stackDraft])
  // El borrador de `data/stack.env` vive fuera de React: muere con el espacio de
  // trabajo (salir, o pasar del ejemplo al servidor) para no heredarlo otro.
  useEffect(() => () => resetStackDraft(), [mode])
  const pendingCount = changes.length + pendingStack.length

  const baseForm = useCallback((): FormState => {
    if (document === null) return { revision: 0, values: {} }
    if (draftWins(edited, document.revision)) {
      return { revision: edited.revision, values: edited.values }
    }
    return seedForm(document, rows)
  }, [document, edited, rows])

  const update = useCallback(
    (name: string, value: DraftValue) => {
      if (document === null) return
      setFailure(null)
      // El error del servidor es de su dial: editar otro no lo arregla.
      setRejected((current) => (current?.name === name ? null : current))
      setEdited((current) => {
        const base = draftWins(current, document.revision)
          ? current.values
          : seedForm(document, rows).values
        return { revision: document.revision, values: { ...base, [name]: value }, dirty: true }
      })
    },
    [document, rows],
  )

  const restore = useCallback(
    (name: string) => {
      if (document === null) return
      const row = rows.find((item) => item.name === name)
      update(name, draftOf(row?.kind ?? 'text', document.initial[name]))
    },
    [document, rows, update],
  )

  const toFactory = useCallback(
    (name: string) => {
      if (document?.factory === undefined || !(name in document.factory)) return
      const row = rows.find((item) => item.name === name)
      update(name, draftOf(row?.kind ?? 'text', document.factory[name]))
    },
    [document, rows, update],
  )

  const touch = useCallback((name: string) => {
    setTouched((current) => {
      if (current.has(name)) return current
      const next = new Set(current)
      next.add(name)
      return next
    })
  }, [])

  const issue = useCallback(
    (row: ParameterRow) => {
      // El `400` del servidor nombra el dial: ese mensaje manda en su fila y
      // trae la línea del YAML cuando el documento no se puede leer (IM16).
      if (rejected?.name === row.name) return rejected.message
      if (!attempted && !touched.has(row.name)) return null
      return localIssue(row, values[row.name], document?.initial[row.name])
    },
    [attempted, document, rejected, touched, values],
  )

  const discard = useCallback(() => {
    setEdited(null)
    clearStackDraft()
    setFailure(null)
    setRejected(null)
    setAttempted(false)
    setTouched(new Set())
  }, [])

  const publish = useCallback(() => {
    if (document === null || publishing) return
    if (!isOperador) {
      setFailure({
        title: 'Tu rol no puede publicar',
        body: 'Publicar la configuración es del rol operador.',
        reload: false,
      })
      return
    }
    if (pendingCount === 0) return
    setAttempted(true)
    const form = baseForm()
    const invalid = rows.filter(
      (row) => localIssue(row, form.values[row.name], document.initial[row.name]),
    )
    const first = invalid[0]
    if (first !== undefined) {
      setSection(first.section)
      setQuery('')
      setFailure({
        title: 'Revisa los campos marcados',
        body:
          invalid.length === 1
            ? `«${first.label}»: ${localIssue(first, form.values[first.name], document.initial[first.name])}`
            : `Hay ${invalid.length} campos por corregir. El primero es «${first.label}».`,
        reload: false,
      })
      globalThis.document.getElementById(`param-${first.name}`)?.focus()
      return
    }

    if (mode === 'example') {
      // Sin servidor no hay quien lea el YAML: el ejemplo solo publica JSON, que
      // es como lo pinta. Guardarlo como texto cambiaría el tipo del dial.
      const unreadable = rows.find(
        (row) => row.kind === 'document' && typeof documentValue(form.values[row.name]) === 'string',
      )
      if (unreadable !== undefined) {
        setSection(unreadable.section)
        setQuery('')
        setFailure({
          title: 'El ejemplo solo publica JSON',
          body: `«${unreadable.label}» no es JSON. Sin servidor no se valida YAML; conéctate para publicarlo.`,
          reload: false,
        })
        globalThis.document.getElementById(`param-${unreadable.name}`)?.focus()
        return
      }
      if (pendingStack.length > 0) {
        clearStackDraft()
        void message.info('En el ejemplo no se guarda data/stack.env.')
      }
      if (changes.length === 0) return
      setEdited({ revision: document.revision + 1, values: form.values, dirty: false })
      setDocument({
        ...document,
        revision: document.revision + 1,
        values: publishedFrom(form.values, rows),
        initial: publishedFrom(form.values, rows),
        actor: 'ejemplo',
        updated_at: new Date().toISOString(),
      })
      setFailure(null)
      setRejected(null)
      setAttempted(false)
      void message.success('Publicado en este ejemplo. El servidor no ha cambiado.')
      return
    }

    setPublishing(true)
    // Si `data/stack.env` ya se escribió y fallan los diales, el aviso lo dice.
    let stackWritten = false
    const noted = (failure: SaveFailure) => (stackWritten ? withStackSaved(failure) : failure)
    const publishDials = () =>
      api
      .post<{ revision: number }>('/config', savePayload(form, document, rows))
      .then(async (result) => {
        setEdited({ revision: result.revision, values: form.values, dirty: false })
        setFailure(null)
        setRejected(null)
        setAttempted(false)
        void message.success('Publicado. Las próximas revisiones usarán esta versión.')
        try {
          setDocument(await api.get<ConfigDocument>('/api/config'))
        } catch {
          setFailure({
            title: 'Publicado, pero no se pudo releer',
            body: 'El guardado llegó. Recarga para ver la revisión que quedó.',
            reload: true,
          })
        }
      })
      .catch(async (error: unknown) => {
        const described = noted(describeSaveFailure(error))
        setFailure(described)
        const blamed = rejectedField(error)
        setRejected(blamed)
        // Como con un error local: se lleva a la persona a la fila culpada, que
        // puede estar en otra sección.
        const row = blamed === null ? undefined : rows.find((item) => item.name === blamed.name)
        if (row !== undefined) {
          setSection(row.section)
          setQuery('')
          globalThis.document.getElementById(`param-${row.name}`)?.focus()
        }
        if (error instanceof ApiError && error.status === 409) {
          try {
            const next = await api.get<ConfigDocument>('/api/config')
            setDocument(next)
            setEdited(null)
            setFailure(
              noted({
                title: described.title,
                body: 'El formulario muestra lo publicado. Los cambios que no habías publicado se han descartado.',
                reload: false,
              }),
            )
          } catch {
            // La relectura falló: el aviso pide recargar y el borrador sigue.
          }
        }
      })

    // `data/stack.env` primero: si no se puede escribir, no se publica nada y el
    // panel conserva los dos borradores.
    const writeStack = async (): Promise<boolean> => {
      if (pendingStack.length === 0) return true
      try {
        setStackEnv(await api.post<StackEnv>('/api/stack/env', { values: stackValues(stackDraft) }))
        stackWritten = true
        clearStackDraft()
        void refreshPending()
        return true
      } catch {
        setFailure({
          title: 'No se pudo guardar el proveedor',
          body: 'data/stack.env no ha cambiado y no se ha publicado nada. Vuelve a intentarlo.',
          reload: false,
        })
        return false
      }
    }

    void (async () => {
      if (!(await writeStack())) return
      if (changes.length > 0) {
        await publishDials()
      } else {
        setFailure(null)
        setAttempted(false)
        void message.success('Guardado en data/stack.env. El panel dice qué hay que reiniciar.')
      }
    })().finally(() => setPublishing(false))
  }, [
    baseForm,
    changes.length,
    document,
    isOperador,
    message,
    mode,
    pendingCount,
    pendingStack.length,
    publishing,
    rows,
    setSection,
    stackDraft,
  ])

  const value = useMemo<WorkspaceValue>(
    () => ({
      mode,
      status,
      loadError,
      document,
      rows,
      values,
      changes,
      stackChanges: pendingStack,
      pendingCount,
      publishing,
      failure,
      section,
      menu,
      query,
      attempted,
      touched,
      canPublish: isOperador && pendingCount > 0 && !publishing && status === 'ready',
      setSection,
      showMenu,
      setQuery,
      update,
      restore,
      restoreStack,
      toFactory,
      touch,
      issue,
      discard,
      publish,
      reload: () => void load(),
    }),
    [
      mode,
      status,
      loadError,
      document,
      rows,
      values,
      changes,
      pendingStack,
      pendingCount,
      publishing,
      failure,
      section,
      menu,
      query,
      attempted,
      touched,
      isOperador,
      setSection,
      showMenu,
      update,
      restore,
      toFactory,
      touch,
      issue,
      discard,
      publish,
      load,
    ],
  )

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>
}

/** El documento completo que publicaría el servidor. */
function publishedFrom(values: Draft, rows: readonly ParameterRow[]): Record<string, unknown> {
  const next: Record<string, unknown> = {}
  for (const row of rows) {
    const value = values[row.name]
    if (row.kind === 'bool') next[row.name] = value === true
    else if (row.kind === 'document') next[row.name] = documentValue(value)
    else if (row.kind === 'number') next[row.name] = Number(String(value ?? '').trim())
    else next[row.name] = String(value ?? '').trim()
  }
  return next
}

export function useWorkspace(): WorkspaceValue {
  const value = useContext(WorkspaceContext)
  if (value === null) throw new Error('useWorkspace fuera de WorkspaceProvider')
  return value
}
