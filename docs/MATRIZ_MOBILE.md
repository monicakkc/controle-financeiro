# Matriz mobile — breakpoints, evidências e protocolo

## Breakpoints do CSS

| Faixa | Regras principais |
|---|---|
| `> 1100px` | Sidebar fixa (252 px), tabelas normais com rolagem interna (`.table-scroll`), resumos em 4/6 colunas |
| `901–1100px` | Sidebar 220 px, resumos em 2 colunas, grade de conteúdo em 1 coluna, **tabelas viram cartões** (`responsive-cards`) |
| `681–900px` | Sidebar fora da tela + botão hambúrguer, conteúdo em largura total, formulários em 1 coluna, filtros de movimentações em 2 colunas |
| `≤ 680px` | Regras legadas equivalentes às de 900 px para a sidebar e o painel de lançamento rápido |
| `≤ 560px` | Resumos em 1 coluna, filtros em 1 coluna |

Larguras da matriz e faixas correspondentes: 360/390 (≤560), 681/693/768/900 (681–900), 1.024 (901–1100), 1.280 (>1100). Não há breakpoint entre 680 e 681 além das regras legadas equivalentes — nenhuma diferença visual é esperada entre 693 e 768 além do espaço disponível.

Rolagens horizontais **intencionais e contidas** (não vazam para a página): `.table-scroll` em telas largas e `.chart-scroll` nos SVGs dos Gráficos (`min-width: 560px` interno).

## Evidência medida em 2026-12-14 (viewport de 650 px)

Auditadas com `document.documentElement.scrollWidth <= window.innerWidth`, menor fonte computada e console:

| Página | Overflow | Fonte mínima | Erros no console |
|---|---|---|---|
| Visão do mês | não | 12 px | 0 |
| Movimentações | não | 12 px | 0 |
| Pendências | não | 12 px | 0 |
| Gráficos | não | 12 px | 0 |
| Relatórios | não | 12 px | 0 |
| Recorrências | não | 12 px | 0 |
| Contas | não | 12 px | 0 |
| Faturas do cartão | não | 12 px | 0 |
| Dívidas | não | 12 px | 0 |
| Importações | não | 12 px | 0 |
| Compras do cartão | não | 12 px | 0 |

A viewport de 650 px exercita a faixa de 681–900 px (menu hambúrguer ativo, tabelas-cartão, filtros em 2 colunas). As demais faixas foram verificadas por leitura das regras de mídia e pelos screenshots das fases anteriores; a conferência nas larguras exatas restantes depende de redimensionar a janela/dispositivo (a ferramenta de navegador embutida não emula dispositivos, bloqueia popups e o `X-Frame-Options: DENY` impede medir via iframe).

## Protocolo para completar a matriz

Em qualquer navegador desktop na rede local, abra cada página, redimensione a janela para a largura alvo e cole no console do desenvolvedor (F12 → Console; o navegador pode pedir para digitar `allow pasting` na primeira vez):

```js
(() => {
  const de = document.documentElement;
  const bad = [...document.querySelectorAll('body *')]
    .filter(el => { const r = el.getBoundingClientRect(); return r.width > 0 && (r.right > innerWidth + 1 || r.left < -1); })
    .slice(0, 10)
    .map(el => el.tagName + '.' + el.className);
  return { sw: de.scrollWidth, iw: innerWidth, overflow: de.scrollWidth > innerWidth, bad };
})()
```

Páginas do checklist: `/`, `/movimentacoes/`, `/pendencias/`, `/graficos/`, `/relatorios/`, `/recorrencias/`, `/contas/`, `/cartoes/faturas/`, `/cartoes/compras/`, `/dividas/`, `/importacoes/`.

Critério de aceite por largura: `overflow: false` e nenhum elemento fora da viewport fora dos contêineres de rolagem interna (`.table-scroll`, `.chart-scroll`, sidebar off-canvas fechada).
