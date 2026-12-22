import { FooterGrassFringe } from './landing/FooterGrassFringe'
import {
  FOOTER_LEGAL_LINKS,
  FOOTER_PRODUCT_LINKS,
  FOOTER_SECURITY_NOTE,
} from './landing/landingData'

/** Лаконичный публичный подвал в стиле лендинга со ступенчатой пиксельной травой. */
export function PublicFooter({ isAuthenticated = false }: { isAuthenticated?: boolean }) {
  const productLinks = isAuthenticated
    ? [
        { label: 'Мои проекты', href: '/projects' },
        { label: 'Вопросы и ответы', href: '/faq' },
      ]
    : FOOTER_PRODUCT_LINKS

  return (
    <footer className="gm-public-footer">
      <div className="gm-public-footer-inner">
        <div className="gm-public-footer-brand">
          <a href="/" className="gm-public-footer-wordmark" aria-label="GupkaMentor — на главную">
            GupkaMentor
          </a>
          <p className="gm-public-footer-note">{FOOTER_SECURITY_NOTE}</p>
        </div>

        <nav className="gm-public-footer-col" aria-label="Продукт">
          <p className="gm-public-footer-heading">Продукт</p>
          <ul>
            {productLinks.map(link => (
              <li key={link.href}>
                <a href={link.href}>{link.label}</a>
              </li>
            ))}
          </ul>
        </nav>

        <nav className="gm-public-footer-col" aria-label="Правовая информация">
          <p className="gm-public-footer-heading">Документы</p>
          <ul>
            {FOOTER_LEGAL_LINKS.map(link => (
              <li key={link.href}>
                <a href={link.href}>{link.label}</a>
              </li>
            ))}
          </ul>
        </nav>
      </div>
      <FooterGrassFringe className="gm-footer-fringe gm-public-footer-fringe" />
    </footer>
  )
}
