import { SECTIONS, selectedEngine } from '@/config/catalog'
import { sectionCounts } from '@/config/listing'
import { useWorkspace } from '@/config/workspace'

export function SectionsPanel() {
  const workspace = useWorkspace()
  const counts = sectionCounts(workspace.rows, selectedEngine(workspace.values))
  const visible = SECTIONS.filter((section) => (counts[section.id] ?? 0) > 0 || section.id === workspace.section)

  return (
    <nav className="panel-scroll section-nav" aria-label="Secciones de configuración">
      {visible.map((section) => {
        const current = section.id === workspace.section
        return (
          <button
            key={section.id}
            type="button"
            className="section-button"
            aria-current={current ? 'true' : undefined}
            onClick={() => workspace.setSection(section.id)}
          >
            <span>{section.title}</span>
            <span className="section-item__count">{counts[section.id] ?? 0}</span>
          </button>
        )
      })}
    </nav>
  )
}
