import { useState } from 'react'
import {
  Archive,
  Bot,
  FileText,
  LayoutDashboard,
  Menu,
  Settings2,
  Sparkles,
  X,
} from 'lucide-react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'

const navigation = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/documents', label: 'Documents', icon: FileText },
  { to: '/chat', label: 'AI Chat', icon: Bot },
  { to: '/history', label: 'Chat history', icon: Archive },
]

const pageLabels = {
  '/': 'Dashboard',
  '/documents': 'Documents',
  '/chat': 'AI Chat',
  '/history': 'Chat history',
  '/settings': 'Settings',
}

function AppShell() {
  const [menuOpen, setMenuOpen] = useState(false)
  const location = useLocation()
  const pageLabel = pageLabels[location.pathname] ?? 'Workspace'

  return (
    <div className="app-shell">
      <button
        aria-label="Close navigation"
        className={`mobile-backdrop ${menuOpen ? 'backdrop-open' : ''}`}
        onClick={() => setMenuOpen(false)}
        type="button"
      />
      <aside className={`sidebar ${menuOpen ? 'sidebar-open' : ''}`}>
        <NavLink
          aria-label="IntelliDocs AI home"
          className="brand"
          onClick={() => setMenuOpen(false)}
          to="/"
        >
          <span className="brand-mark">
            <Sparkles size={19} strokeWidth={1.8} />
          </span>
          <span>
            <span className="brand-name block">IntelliDocs AI</span>
            <span className="brand-caption block">Private workspace</span>
          </span>
        </NavLink>

        <p className="nav-label">Workspace</p>
        <nav aria-label="Main navigation" className="nav-group">
          {navigation.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
              end={end}
              key={to}
              onClick={() => setMenuOpen(false)}
              to={to}
            >
              <Icon aria-hidden="true" className="nav-icon" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <p className="nav-label">Preferences</p>
        <nav aria-label="Preferences" className="nav-group">
          <NavLink
            className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
            onClick={() => setMenuOpen(false)}
            to="/settings"
          >
            <Settings2 aria-hidden="true" className="nav-icon" />
            <span>Settings</span>
          </NavLink>
        </nav>

        <div className="sidebar-spacer" />
        <section aria-label="Local AI status" className="local-card">
          <div className="local-card-title">
            <span className="local-dot" />
            <span>Local AI stack</span>
          </div>
          <p>Gemma 3 1B runs on your machine. Your documents stay private.</p>
        </section>
        <div className="sidebar-profile">
          <span className="avatar">ID</span>
          <span>
            <span className="profile-name block">Local workspace</span>
            <span className="profile-caption block">Personal account</span>
          </span>
        </div>
      </aside>

      <div className="main-panel">
        <header className="topbar">
          <div className="topbar-left">
            <button
              aria-expanded={menuOpen}
              aria-label={menuOpen ? 'Close menu' : 'Open menu'}
              className="mobile-menu-button"
              onClick={() => setMenuOpen((open) => !open)}
              type="button"
            >
              {menuOpen ? <X size={18} /> : <Menu size={18} />}
            </button>
            <span className="breadcrumb">Workspace</span>
            <span className="topbar-divider" />
            <span aria-current="page" className="breadcrumb-current">
              {pageLabel}
            </span>
          </div>
          <div className="topbar-right">
            <span className="local-status">
              <span className="local-dot" />
              Local-only processing
            </span>
            <span aria-label="Local workspace" className="topbar-avatar">
              ID
            </span>
          </div>
        </header>
        <main className="page-content">
          <Outlet />
        </main>
      </div>
    </div>
  )
}

export default AppShell
