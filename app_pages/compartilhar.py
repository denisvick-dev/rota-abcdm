"""Dashboard consolidado (imagem) de Volumetria + Quebra para WhatsApp.

Gera um PNG único, no padrão visual TOTALE, com os KPIs do dia,
a volumetria (indicadores + equipes) e a quebra (segmentos + principais
motivos), calculado a partir da base filtrada da página principal.
O envio usa a Web Share API (``navigator.share`` com arquivo) quando
disponível; sem ela, cai para o link ``wa.me`` com o resumo em texto
(a imagem segue pelo botão de download).
"""

from __future__ import annotations

import base64
import json
from datetime import datetime
from io import BytesIO
from typing import Any

import pandas as pd
import streamlit.components.v1 as components
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.patches import FancyBboxPatch

from app_pages.quebra_geral import (
    SEGMENTOS,
    causa_raiz,
    contar,
    contar_os,
    preparar_base,
    resumo_segmentos,
    taxa_quebra,
)
from services.atividades import format_integer, format_percent
from services.base_diaria import add_team_metadata, entity_set, load_asset_snapshot
from services.volumetria import (
    eligible_projection_activities,
    volume_day_orders,
    volume_metrics_for,
    volume_status_frame,
)

NAVY = "#012869"
ORANGE = "#F37C04"
INK = "#122033"
MUTED = "#64748B"
GREEN = "#047857"
RED = "#B91C1C"
BORDER = "#E6EDF5"
PAGE_BG = "#F3F6FB"

MAX_EQUIPES = 7
MAX_MOTIVOS = 5


def _data_mais_recente(datas: pd.Series) -> str:
    """Última data (cronológica) entre os valores preenchidos de ``Data``."""
    valores = [str(v).strip() for v in datas.unique() if str(v).strip()]
    if not valores:
        return ""

    def chave(valor: str):
        parsed = pd.to_datetime(valor, dayfirst=True, errors="coerce")
        return parsed if not pd.isna(parsed) else pd.Timestamp.min

    return max(valores, key=chave)


def montar_resumo(atividades: pd.DataFrame, source_name: str) -> dict[str, Any]:
    """Consolida Volumetria + Quebra da base filtrada em um único resumo."""
    filtrada = atividades.copy() if atividades is not None else pd.DataFrame()
    base_quebra = preparar_base(filtrada)

    # --- Quebra (Contratos = Contrato*, O.S. = Σ Total) ---
    if not base_quebra.empty:
        executadas_q = contar(base_quebra, base_quebra["Status Quebra"].eq("Executada"))
        nao_executadas_q = contar(
            base_quebra, base_quebra["Status Quebra"].eq("Não Executada")
        )
        pendentes_q = contar(base_quebra, base_quebra["Status Quebra"].eq("Pendente"))
        contratos = contar_os(base_quebra)
        os_total = contar(base_quebra)
        quebra = float(
            taxa_quebra(
                nao_executadas_q,
                executadas_q,
                total=os_total,
                pendentes=pendentes_q,
            )
        )
        resumo_seg = resumo_segmentos(base_quebra)
        segmentos = [
            {
                "segmento": str(row["Segmento"]),
                "os": int(
                    base_quebra.loc[
                        base_quebra["_Segmento"].eq(row["Segmento"]), "_Tarefas"
                    ].sum()
                ),
                "nao_executadas": int(row["Tarefas não executadas"]),
                "quebra": float(row["Quebra"]),
                "meta": float(row["Meta"]),
            }
            for _, row in resumo_seg.iterrows()
        ]
        motivos = [
            (
                str(row["Motivo de Baixa"])[:64],
                int(row["Tarefas"]),
                float(row["% do Total"]),
            )
            for _, row in causa_raiz(base_quebra, top_n=MAX_MOTIVOS).iterrows()
        ]
    else:
        executadas_q = nao_executadas_q = pendentes_q = contratos = os_total = 0
        quebra = 0.0
        segmentos = [
            {"segmento": s, "os": 0, "nao_executadas": 0, "quebra": 0.0, "meta": 0.2}
            for s in SEGMENTOS
        ]
        motivos = []

    # --- Volumetria (dia mais recente da base filtrada) ---
    metricas_vol: dict[str, float] = {}
    equipes: list[dict[str, Any]] = []
    data_dia = ""
    if not filtrada.empty and "Status da Atividade" in filtrada.columns:
        elegiveis = eligible_projection_activities(filtrada)
        data_dia = _data_mais_recente(elegiveis["Data"]) if "Data" in elegiveis else ""
        dia = (
            elegiveis.loc[elegiveis["Data"].astype(str).eq(data_dia)]
            if data_dia
            else elegiveis
        )
        classificado = volume_status_frame(add_team_metadata(dia, load_asset_snapshot()))
        ordens = volume_day_orders(classificado)
        if not ordens.empty:
            tecnicos = len(entity_set(classificado, "Recurso"))
            metricas_vol = volume_metrics_for(ordens, tecnicos)
            tecnicos_por_monitor = {
                str(monitor): len(entity_set(group, "Recurso"))
                for monitor, group in classificado.groupby(
                    "_EquipeMonitor", dropna=False, sort=False
                )
            }
            for monitor, grupo in ordens.groupby(
                "_EquipeMonitor", dropna=False, sort=False
            ):
                metricas = volume_metrics_for(
                    grupo, tecnicos_por_monitor.get(str(monitor), 0)
                )
                equipes.append(
                    {
                        "monitor": str(monitor)[:30],
                        "tecnicos": int(metricas["technicians"]),
                        "total": int(metricas["total"]),
                        "executadas": int(metricas["executed"]),
                        "quebra": float(metricas["break_rate"]),
                    }
                )
            equipes.sort(key=lambda item: (-item["total"], item["monitor"]))
            equipes = equipes[:MAX_EQUIPES]

    resumo: dict[str, Any] = {
        "data": data_dia,
        "fonte": (source_name or "")[:72],
        "contratos": contratos,
        "os_total": os_total,
        "executadas": executadas_q,
        "nao_executadas": nao_executadas_q,
        "pendentes": pendentes_q,
        "quebra": quebra,
        "volumetria": metricas_vol,
        "equipes": equipes,
        "segmentos": segmentos,
        "motivos": motivos,
    }
    resumo["texto_whatsapp"] = _texto_whatsapp(resumo)
    return resumo


def _texto_whatsapp(resumo: dict[str, Any]) -> str:
    vol = resumo["volumetria"]
    linhas = [
        f"📊 *Dashboard ABCDM{' — ' + resumo['data'] if resumo['data'] else ''}*",
        f"Contratos: {format_integer(resumo['contratos'])} · "
        f"O.S.: {format_integer(resumo['os_total'])}",
        f"Quebra: {format_percent(resumo['quebra'])} (meta 20%) · "
        f"Executadas: {format_integer(resumo['executadas'])} · "
        f"Não executadas: {format_integer(resumo['nao_executadas'])}",
    ]
    if vol:
        linhas.append(
            f"Projeção final: {format_integer(int(vol['projection']))} O.S. · "
            f"Execução: {format_percent(vol['exec_rate'])}"
        )
    if resumo["motivos"]:
        linhas.append("Principais motivos de quebra:")
        linhas += [
            f"• {motivo} ({format_integer(tarefas)} O.S.)"
            for motivo, tarefas, _ in resumo["motivos"][:3]
        ]
    return "\n".join(linhas)


def _caixa(ax, x, y, w, h, face, edge="none", lw=0.0):
    ax.add_patch(
        FancyBboxPatch(
            (x, y),
            w,
            h,
            boxstyle="round,pad=0,rounding_size=1.1",
            fc=face,
            ec=edge,
            lw=lw,
            mutation_aspect=1,
        )
    )


def _linha(ax, x, y, w, color=BORDER, lw=1.1):
    ax.plot([x, x + w], [y, y], color=color, lw=lw, solid_capstyle="butt")


def _texto(ax, x, y, conteudo, size=10, weight="normal", color=INK, ha="left"):
    ax.text(
        x, y, conteudo, fontsize=size, fontweight=weight, color=color,
        ha=ha, va="center", family="DejaVu Sans",
    )


def gerar_imagem_dashboard(resumo: dict[str, Any]) -> bytes:
    """Renderiza o resumo em PNG (2000px de largura) no padrão TOTALE."""
    vol = resumo["volumetria"]
    n_equipes = len(resumo["equipes"])
    n_motivos = len(resumo["motivos"])
    altura = 91 + max(n_equipes, 1) * 2.3 + max(n_motivos, 1) * 2.3

    fig = Figure(figsize=(10, altura / 10), dpi=200)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 100)
    ax.set_ylim(0, altura)
    ax.axis("off")
    ax.add_patch(FancyBboxPatch((0, 0), 100, altura, boxstyle="square,pad=0",
                                fc=PAGE_BG, ec="none", mutation_aspect=1))

    # Cabeçalho
    ax.add_patch(FancyBboxPatch((0, altura - 15), 100, 15, boxstyle="square,pad=0",
                                fc=NAVY, ec="none", mutation_aspect=1))
    ax.add_patch(FancyBboxPatch((0, altura - 15.9), 100, 0.9, boxstyle="square,pad=0",
                                fc=ORANGE, ec="none", mutation_aspect=1))
    _texto(ax, 6, altura - 6.2, "DASHBOARD ABCDM", size=19, weight="bold", color="#FFFFFF")
    _texto(ax, 6, altura - 11.4, "Volumetria & Quebra Geral", size=11.5, color="#FDBA74")
    rotulo_data = resumo["data"] or datetime.now().strftime("%d/%m/%Y")
    _texto(ax, 94, altura - 6.2, rotulo_data, size=13, weight="bold", color="#FFFFFF", ha="right")
    _texto(ax, 94, altura - 11.4, "imagem p/ WhatsApp", size=9.5, color="#BFDBFE", ha="right")

    y = altura - 19.4
    _texto(ax, 6, y, f"Fonte: {resumo['fonte']}" if resumo["fonte"] else "Base diária",
           size=8.5, color=MUTED)

    # KPIs
    y -= 3.2
    quebra_cor = RED if resumo["quebra"] > 0.20 else GREEN
    projecao = int(vol.get("projection", 0)) if vol else 0
    cartoes = [
        ("CONTRATOS", format_integer(resumo["contratos"]), "Contrato* distintos", NAVY),
        ("O.S. TOTAL", format_integer(resumo["os_total"]), "Σ Total", NAVY),
        ("QUEBRA", format_percent(resumo["quebra"]), "meta 20%", quebra_cor),
        ("PROJEÇÃO FINAL", format_integer(projecao), "O.S. projetadas", NAVY),
    ]
    largura_cartao, gap = 21.4, 1.6
    for i, (rotulo, valor, legenda, cor) in enumerate(cartoes):
        x = 5.2 + i * (largura_cartao + gap)
        _caixa(ax, x, y - 11, largura_cartao, 11, "#FFFFFF", edge=BORDER, lw=1.0)
        _texto(ax, x + 2.2, y - 3.1, rotulo, size=7.8, weight="bold", color=MUTED)
        _texto(ax, x + 2.2, y - 6.8, valor, size=16, weight="bold", color=cor)
        _texto(ax, x + 2.2, y - 9.4, legenda, size=7.6, color=MUTED)
    y -= 14.6

    # Seção Volumetria
    _texto(ax, 6, y, "VOLUMETRIA", size=12.5, weight="bold", color=NAVY)
    _linha(ax, 6, y - 1.5, 88)
    y -= 4.4
    if vol:
        col_esq = [
            ("Total alocado", format_integer(int(vol["total"]))),
            ("Executadas", format_integer(int(vol["executed"]))),
            ("Não executadas", format_integer(int(vol["unproductive"]))),
            ("Pendentes", format_integer(int(vol["pending"]))),
        ]
        col_dir = [
            ("Projeção final", format_integer(projecao)),
            ("Taxa de execução", format_percent(vol["exec_rate"])),
            ("Técnicos", format_integer(int(vol["technicians"]))),
            ("O.S. / técnico", format_integer(int(round(vol["orders_per_tech"]))) if vol["orders_per_tech"] else "0"),
        ]
        for j, (rotulo, valor) in enumerate(col_esq):
            _texto(ax, 6, y - j * 2.5, rotulo, size=9.5, color=MUTED)
            _texto(ax, 30, y - j * 2.5, valor, size=10.5, weight="bold")
        for j, (rotulo, valor) in enumerate(col_dir):
            _texto(ax, 54, y - j * 2.5, rotulo, size=9.5, color=MUTED)
            _texto(ax, 80, y - j * 2.5, valor, size=10.5, weight="bold")
        y -= 11.4
        _texto(ax, 6, y, "Por monitor", size=10, weight="bold", color=NAVY)
        y -= 2.9
        _texto(ax, 6, y, "Monitor", size=8.2, weight="bold", color=MUTED)
        _texto(ax, 44, y, "Téc.", size=8.2, weight="bold", color=MUTED, ha="right")
        _texto(ax, 58, y, "Alocado", size=8.2, weight="bold", color=MUTED, ha="right")
        _texto(ax, 74, y, "Exec.", size=8.2, weight="bold", color=MUTED, ha="right")
        _texto(ax, 94, y, "Quebra", size=8.2, weight="bold", color=MUTED, ha="right")
        y -= 0.7
        _linha(ax, 6, y, 88)
        y -= 2.2
        for equipe in resumo["equipes"] or [
            {"monitor": "Sem dados no dia", "tecnicos": 0, "total": 0, "executadas": 0, "quebra": 0.0}
        ]:
            _texto(ax, 6, y, equipe["monitor"], size=9.3)
            _texto(ax, 44, y, format_integer(equipe["tecnicos"]), size=9.3, ha="right")
            _texto(ax, 58, y, format_integer(equipe["total"]), size=9.3, weight="bold", ha="right")
            _texto(ax, 74, y, format_integer(equipe["executadas"]), size=9.3, ha="right")
            _texto(ax, 94, y, format_percent(equipe["quebra"]), size=9.3,
                   color=RED if equipe["quebra"] > 0.20 else GREEN, weight="bold", ha="right")
            y -= 2.3
    else:
        _texto(ax, 6, y - 1, "Sem registros válidos de volumetria no dia.", size=9.5, color=MUTED)
        y -= 5.5

    y -= 2.2
    # Seção Quebra por segmento
    _texto(ax, 6, y, "QUEBRA POR SEGMENTO", size=12.5, weight="bold", color=NAVY)
    _linha(ax, 6, y - 1.5, 88)
    y -= 4.4
    _texto(ax, 6, y, "Segmento", size=8.2, weight="bold", color=MUTED)
    _texto(ax, 46, y, "O.S.", size=8.2, weight="bold", color=MUTED, ha="right")
    _texto(ax, 62, y, "Não exec.", size=8.2, weight="bold", color=MUTED, ha="right")
    _texto(ax, 80, y, "Quebra", size=8.2, weight="bold", color=MUTED, ha="right")
    _texto(ax, 94, y, "Meta", size=8.2, weight="bold", color=MUTED, ha="right")
    y -= 0.7
    _linha(ax, 6, y, 88)
    y -= 2.3
    for seg in resumo["segmentos"]:
        _texto(ax, 6, y, seg["segmento"], size=9.3)
        _texto(ax, 46, y, format_integer(seg["os"]), size=9.3, ha="right")
        _texto(ax, 62, y, format_integer(seg["nao_executadas"]), size=9.3, ha="right")
        cor_q = MUTED if not seg["os"] else (GREEN if seg["quebra"] <= seg["meta"] else RED)
        _texto(ax, 80, y, format_percent(seg["quebra"]) if seg["os"] else "—",
               size=9.3, weight="bold", color=cor_q, ha="right")
        _texto(ax, 94, y, format_percent(seg["meta"]), size=9.3, color=MUTED, ha="right")
        y -= 2.35
    _linha(ax, 6, y + 0.9, 88, color=NAVY, lw=1.6)
    y -= 1.4
    _texto(ax, 6, y, "TOTAL GERAL", size=9.5, weight="bold", color=NAVY)
    _texto(ax, 46, y, format_integer(resumo["os_total"]), size=9.5, weight="bold", ha="right")
    _texto(ax, 62, y, format_integer(resumo["nao_executadas"]), size=9.5, weight="bold", ha="right")
    _texto(ax, 80, y, format_percent(resumo["quebra"]), size=10, weight="bold",
           color=quebra_cor, ha="right")
    _texto(ax, 94, y, format_percent(0.20), size=9.5, color=MUTED, ha="right")
    y -= 4.6

    # Principais motivos
    _texto(ax, 6, y, "Principais motivos de quebra", size=10.5, weight="bold", color=NAVY)
    y -= 3.1
    if resumo["motivos"]:
        for motivo, tarefas, pct in resumo["motivos"]:
            _texto(ax, 6, y, f"• {motivo}", size=9.3)
            _texto(ax, 94, y, f"{format_integer(tarefas)} O.S. ({format_percent(pct)})",
                   size=9.3, color=MUTED, ha="right")
            y -= 2.3
    else:
        _texto(ax, 6, y, "Nenhuma quebra registrada no recorte.", size=9.3, color=MUTED)
        y -= 2.3

    # Rodapé
    y -= 1.2
    _linha(ax, 6, y + 1.6, 88)
    gerado = datetime.now().strftime("%d/%m/%Y %H:%M")
    _texto(ax, 6, y, f"Gerado pelo Painel ABCDM · {gerado}", size=7.8, color=MUTED)
    _texto(ax, 94, y, "Contratos = Contrato* · O.S. = Σ Total", size=7.8, color=MUTED, ha="right")

    canvas = FigureCanvasAgg(fig)
    buffer = BytesIO()
    canvas.print_figure(buffer, format="png")
    return buffer.getvalue()


def render_envio_whatsapp(image_bytes: bytes, texto: str) -> None:
    """Botão de envio: Web Share API com a imagem; fallback para wa.me."""
    b64 = base64.b64encode(image_bytes).decode("ascii")
    html = f"""
    <button id="wa-dashboard-btn" style="
        width:100%;height:44px;border:none;border-radius:10px;cursor:pointer;
        background:#128C4B;color:#fff;font-size:15px;font-weight:700;
        font-family:Inter,system-ui,sans-serif;">Enviar no WhatsApp</button>
    <script>
    document.getElementById('wa-dashboard-btn').addEventListener('click', async () => {{
      const texto = {json.dumps(texto, ensure_ascii=False)};
      try {{
        const bytes = Uint8Array.from(atob('{b64}'), c => c.charCodeAt(0));
        const arquivo = new File([bytes], 'dashboard_abcdm.png', {{type: 'image/png'}});
        if (navigator.canShare && navigator.canShare({{files: [arquivo]}})) {{
          await navigator.share({{files: [arquivo], title: 'Dashboard ABCDM', text: texto}});
          return;
        }}
      }} catch (erro) {{
        if (erro && erro.name === 'AbortError') return;
      }}
      window.open('https://wa.me/?text=' + encodeURIComponent(texto), '_blank');
    }});
    </script>
    """
    components.html(html, height=52)
