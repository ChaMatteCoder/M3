// Ícones de estado em SVG (sem emoji, que muda de desenho e de cor conforme a fonte do sistema).
// Herdam a cor do texto (currentColor) e o tamanho da letra (1em); o texto do estado continua ao lado (M3-RQ-04).
const dot = (cx, cy, r) => <circle cx={cx} cy={cy} r={r} fill="currentColor" stroke="none" />

const SHAPES = {
  ok: <path d="M3 8.5 6.5 12 13 4.5" />,
  erro: <path d="M4 4l8 8M12 4l-8 8" />,
  alerta: <><path d="M8 1.9 15 14H1L8 1.9Z" strokeWidth="1.5" /><path d="M8 6.2v3.7" />{dot(8, 11.8, 0.95)}</>,
  aguardando: <><circle cx="8" cy="8" r="6.2" strokeWidth="1.5" /><path d="M8 4.6V8l2.4 1.6" /></>,
  desatualizado: <path d="M4 1.8h8M4 14.2h8M5 1.8V4c0 2 3 2.6 3 4s-3 2-3 4v2.2M11 1.8V4c0 2-3 2.6-3 4s3 2 3 4v2.2" strokeWidth="1.5" />,
  andamento: <>{dot(3.2, 8, 1.4)}{dot(8, 8, 1.4)}{dot(12.8, 8, 1.4)}</>,
  anel: <circle cx="8" cy="8" r="5" />,
  ponto: dot(8, 8, 5.4),
  desconhecido: <><path d="M5.7 5.9a2.4 2.4 0 1 1 3.4 2.1c-.8.4-1.1.9-1.1 1.7v.5" />{dot(8, 12.8, 0.95)}</>,
  parado: <rect x="3.5" y="3.5" width="9" height="9" fill="currentColor" stroke="none" />,
  reconectando: <><path d="M13.2 10A5.5 5.5 0 1 1 11.9 4.1L14.4 6.6" /><path d="M14.4 2.6v4h-4" /></>,
  reinicio: <><path d="M2.8 10A5.5 5.5 0 1 0 4.1 4.1L1.6 6.6" /><path d="M1.6 2.6v4h4" /></>,
  evento: <path d="M9.3 1.5 3.4 9.2h4.1l-1 5.3 6.1-7.8H8.4l.9-5.2Z" fill="currentColor" strokeWidth="1" />,
  mais: <path d="M8 3.5v9M3.5 8h9" />,
  menos: <path d="M3.5 8h9" />,
  info: <><circle cx="8" cy="8" r="6.2" strokeWidth="1.5" /><path d="M8 7.2v4.1" />{dot(8, 4.9, 0.95)}</>,
}

// Em HTML: <Icon name="ok" />. Dentro de outro SVG (unifilar): <Icon name="ok" x={..} y={..} size={11} />.
export function Icon({ name, className, x, y, size }) {
  const shape = SHAPES[name]
  if (!shape) return null
  const box = size != null ? { x, y, width: size, height: size } : { width: '1em', height: '1em' }
  return (
    <svg className={className ? `ico ${className}` : 'ico'} viewBox="0 0 16 16" {...box} fill="none" stroke="currentColor"
      strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      {shape}
    </svg>
  )
}
