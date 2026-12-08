// Modo apresentação (projetor): tema claro e letras maiores. Desligado, a interface segue o tema do sistema
// operacional e os tamanhos de sempre. A escolha fica no navegador, como a aba aberta.
const KEY = 'm3.apresentacao'

export function savedPresentation() {
  try {
    return localStorage.getItem(KEY) === '1'
  } catch {
    return false
  }
}

export function applyPresentation(on) {
  const root = document.documentElement
  root.classList.toggle('projetor', on)
  if (on) root.dataset.theme = 'light'
  else delete root.dataset.theme
}

export function setPresentation(on) {
  applyPresentation(on)
  try {
    localStorage.setItem(KEY, on ? '1' : '0')
  } catch {
    /* armazenamento indisponível: vale só nesta aba */
  }
}

// Tamanho base do texto dos gráficos (ECharts desenha em canvas e não herda o CSS).
export function chartFont() {
  return parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--chart-fs')) || 12
}
