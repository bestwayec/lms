export default function FooterCredit({ compact = false }: { compact?: boolean }) {
  return (
    <footer
      className="gx-footer-credit"
      style={{
        textAlign: 'center',
        padding: compact ? '8px 12px' : '16px 12px',
        fontSize: '0.82rem',
        color: 'var(--text-muted, var(--muted, #64748B))',
      }}
    >
      <a
        href="https://www.instagram.com/rozievkomiljon/"
        target="_blank"
        rel="noopener noreferrer"
        style={{ color: 'inherit', fontWeight: 600, textDecoration: 'none' }}
      >
        Websayt Komiljon Ro‘ziyev tomonidan tayyorlandi
      </a>
    </footer>
  );
}
