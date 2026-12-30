import Markdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'

import { MARKDOWN_BLOCKS } from '@/help/HelpMarkdown'

/** `http:` o `https:` con su `//`. Una ruta relativa o `//otro.sitio` no lo es. */
const HTTP = /^https?:\/\//i

const COMPONENTS: Components = {
  ...MARKDOWN_BLOCKS,
  // Los títulos del informe van dentro de una sección de la ficha.
  h1: ({ children }) => <h3>{children}</h3>,
  h2: ({ children }) => <h3>{children}</h3>,
  h3: ({ children }) => <h4>{children}</h4>,
  a: ({ href = '', children }) =>
    HTTP.test(href) ? (
      // El `title` enseña adónde va: el texto del enlace puede decir otra cosa.
      <a href={href} title={href} target="_blank" rel="noopener noreferrer">
        {children}
      </a>
    ) : (
      <span>{children}</span>
    ),
  // Ni se pide: una imagen remota avisaría a su servidor de quién mira.
  img: ({ alt }) => <em>[imagen{alt ? `: ${alt}` : ''}]</em>,
}

/**
 * El informe que escribe Claude: texto no fiable. El HTML sale como texto, las
 * imágenes no se cargan y solo se puede pulsar un enlace `http(s)` (090 AN11).
 */
export default function ReportMarkdown({ markdown }: { markdown: string }) {
  return (
    <div className="help-md">
      <Markdown
        remarkPlugins={[remarkGfm]}
        components={COMPONENTS}
        urlTransform={(url) => (HTTP.test(url) ? url : '')}
      >
        {markdown}
      </Markdown>
    </div>
  )
}
