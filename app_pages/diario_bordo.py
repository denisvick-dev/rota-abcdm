"""Página Diário de Bordo (lançamento de status da equipe via planilha)."""

import calendar
from datetime import date

import gspread
import pandas as pd
import streamlit as st
from gspread.exceptions import WorksheetNotFound
from gspread_dataframe import set_with_dataframe
from gspread_formatting.dataframe import format_with_dataframe

from components.layout import download_csv, grade_kpis

FIXED_COLUMNS = ["RE", "Técnico", "Monitor"]
IDENTITY_COLUMNS = ["Login", *FIXED_COLUMNS]



SPREADSHEET_URL = (
    "https://docs.google.com/spreadsheets/d/"
    "1cczU9zFmfylM7NnG-RR07wJXMIReUdxZU-GXqS4CMw8/edit"
)

ABAS_MESES = [
    "Janeiro",
    "Fevereiro",
    "Março",
    "Abril",
    "Maio",
    "Junho",
    "Julho",
    "Agosto",
    "Setembro",
    "Outubro",
    "Novembro",
    "Dezembro",
]

MESES_ABREVIA = (
    "jan.", "fev.", "mar.", "abr.", "mai.", "jun.",
    "jul.", "ago.", "set.", "out.", "nov.", "dez.",
)

# Esquema de cores por status: (fundo, texto) — grade diaria e resumo.
STATUS_CORES = {
    "ATIVO": ("#DCFCE7", "#166534"),
    "FALTA": ("#FEE2E2", "#B91C1C"),
    "ATESTADO": ("#FEF3C7", "#B45309"),
    "FOLGA": ("#DBEAFE", "#1D4ED8"),
    "TREINAMENTO": ("#EDE9FE", "#6D28D9"),
    "INOP.": ("#FFE4E6", "#BE123C"),
    "SUSPENSÃO": ("#F1F5F9", "#475569"),
    "SUSPENSAO": ("#F1F5F9", "#475569"),
    "LICENÇA": ("#FFEDD5", "#C2410C"),
    "LICENCA": ("#FFEDD5", "#C2410C"),
    "FÉRIAS": ("#CCFBF1", "#0F766E"),
    "FERIAS": ("#CCFBF1", "#0F766E"),
}

ANO_INICIAL, ANO_FINAL = 2026, 2027
PERIODOS = [(ANO_INICIAL, 12)] + [(ANO_FINAL, mes) for mes in range(1, 13)]
NOMES_PERIODOS = [f"{ABAS_MESES[mes - 1]} {ano}" for ano, mes in PERIODOS]

STATUS_OPCOES = [
    "",
    "ATIVO",
    "FALTA",
    "ATESTADO",
    "FOLGA",
    "TREINAMENTO",
    "INOP.",
]

STATUS_SIGLAS = {
    "ATIVO": "T",
    "FALTA": "F",
    "ATESTADO": "AT",
    "FOLGA": "FO",
    "TREINAMENTO": "TR",
    "INOP.": "INOP.",
    "SUSPENSÃO": "SU",
    "SUSPENSAO": "SU",
    "LICENÇA": "LC",
    "LICENCA": "LC",
    "FÉRIAS": "FE",
    "FERIAS": "FE",
}


@st.cache_resource
def abrir_planilha():
    credenciais = dict(st.secrets["gcp_service_account"])
    cliente = gspread.service_account_from_dict(credenciais)
    return cliente.open_by_url(SPREADSHEET_URL)


@st.cache_data(ttl=30)
def ler_aba(nome_aba: str) -> pd.DataFrame:
    valores = abrir_planilha().worksheet(nome_aba).get_all_values()
    if not valores:
        return pd.DataFrame()
    return pd.DataFrame(valores[1:], columns=valores[0])


def carregar_planilha(nome_aba: str) -> pd.DataFrame:
    df = ler_aba(nome_aba)
    df = df.dropna(how="all").copy()
    df.columns = [str(column).strip() for column in df.columns]

    missing = [column for column in FIXED_COLUMNS if column not in df.columns]
    if missing:
        raise ValueError(
            "Colunas obrigatórias ausentes: " + ", ".join(missing)
        )

    for column in FIXED_COLUMNS:
        df[column] = df[column].fillna("").astype(str).str.strip()
    df["RE"] = df["RE"].str.replace(r"\.0$", "", regex=True)
    if "Login" in df.columns:
        df["Login"] = df["Login"].fillna("").astype(str).str.strip()

    colunas_equipe = [column for column in IDENTITY_COLUMNS if column in df.columns]
    equipe_preenchida = (
        df[colunas_equipe]
        .apply(lambda coluna: coluna.astype(str).str.strip().ne(""))
        .any(axis=1)
    )
    df = df.loc[equipe_preenchida].copy()

    day_columns = [column for column in df.columns if column not in IDENTITY_COLUMNS]
    canonical = {option.upper(): option for option in STATUS_OPCOES if option}
    for column in day_columns:
        cleaned = df[column].fillna("").astype(str).str.strip()
        upper = cleaned.str.upper()
        df[column] = upper.map(canonical).where(upper.isin(canonical), cleaned)
    return df


def salvar_planilha(nome_aba: str, df_atualizado: pd.DataFrame) -> None:
    worksheet = abrir_planilha().worksheet(nome_aba)
    worksheet.clear()
    set_with_dataframe(
        worksheet,
        df_atualizado,
        include_index=False,
        include_column_header=True,
    )
    format_with_dataframe(worksheet, df_atualizado, include_column_header=True)
    ler_aba.clear()


def criar_template_mensal(ano: int, mes: int, equipe: pd.DataFrame) -> pd.DataFrame:
    dias = calendar.monthrange(ano, mes)[1]
    mes_abrev = MESES_ABREVIA[mes - 1]
    colunas_dias = [f"{dia}/{mes_abrev}" for dia in range(1, dias + 1)]
    colunas_equipe = [column for column in IDENTITY_COLUMNS if column in equipe.columns]
    template = equipe[colunas_equipe].copy()
    for coluna in colunas_dias:
        template[coluna] = ""
    if template.empty:
        template = pd.DataFrame(
            [{coluna: "" for coluna in colunas_equipe + colunas_dias}]
        )
    return template[colunas_equipe + colunas_dias]


def carregar_aba_base(mes: int) -> pd.DataFrame:
    try:
        return carregar_planilha(ABAS_MESES[mes - 1])
    except WorksheetNotFound:
        for nome_aba in ABAS_MESES:
            if nome_aba == ABAS_MESES[mes - 1]:
                continue
            try:
                return carregar_planilha(nome_aba)
            except WorksheetNotFound:
                continue
        raise ValueError(
            "Nenhuma aba mensal existente foi encontrada para copiar a equipe."
        )


def criar_aba_mensal(ano: int, mes: int) -> pd.DataFrame:
    nome_aba = f"{ABAS_MESES[mes - 1]} {ano}"
    equipe = carregar_aba_base(mes)
    template = criar_template_mensal(ano, mes, equipe)
    worksheet = abrir_planilha().add_worksheet(
        title=nome_aba,
        rows=max(len(template) + 1, 2),
        cols=len(template.columns),
    )
    set_with_dataframe(
        worksheet,
        template,
        include_index=False,
        include_column_header=True,
    )
    format_with_dataframe(worksheet, template, include_column_header=True)
    ler_aba.clear()
    return carregar_planilha(nome_aba)


def encontrar_nome_coluna(df: pd.DataFrame, colunas_dias: list[str], coluna):
    if isinstance(coluna, int):
        if 0 <= coluna < len(df.columns):
            nome = df.columns[coluna]
            return nome if nome in colunas_dias else None
    if coluna in colunas_dias:
        return coluna
    return None


# --- FUNÇÃO POP-UP (@st.dialog) ---
@st.dialog("Atualizar Status do Técnico")
def abrir_popup_edicao(aba, df_completo, re_tec, nome_tec, monitor_tec, dia_col, status_atual):
    st.markdown(f"**Técnico:** {nome_tec} (`RE: {re_tec}`)")
    st.markdown(f"**Monitor:** {monitor_tec}")
    st.markdown(f"**Data selecionada:** `{dia_col}`")
    st.divider()

    idx_atual = STATUS_OPCOES.index(status_atual) if status_atual in STATUS_OPCOES else 0

    novo_status = st.selectbox(
        "Selecione o novo status:",
        options=STATUS_OPCOES,
        index=idx_atual,
        format_func=lambda x: "(Em branco / Limpar)" if x == "" else x,
    )

    col_salvar, col_cancelar = st.columns(2)
    if col_salvar.button("Salvar no Sheets", icon=":material/save:", type="primary", width="stretch"):
        try:
            df_atualizado = df_completo.copy()
            mascara = df_atualizado["RE"].astype(str).str.strip() == str(re_tec).strip()
            if not mascara.any():
                st.error("Técnico não encontrado na planilha atual.")
            else:
                df_atualizado.loc[mascara, dia_col] = novo_status
                salvar_planilha(aba, df_atualizado)
                st.toast("Status atualizado no Google Sheets.", icon="✅")
                st.rerun()
        except Exception as exc:
            st.error(f"Não foi possível salvar: {exc}")

    if col_cancelar.button("Cancelar", width="stretch"):
        st.rerun()


# --- ESTILO VISUAL DAS CÉLULAS ---
def colorir_status(val):
    status = str(val).strip().upper()
    if status == "":
        return "background-color: #FFFFFF; color: #CBD5E1; text-align: center;"
    bg, fg = STATUS_CORES.get(status, ("#F8FAFC", "#334155"))
    return f"background-color: {bg}; color: {fg}; font-weight: 700; text-align: center;"


def abreviar_status(val):
    status = str(val).strip()
    return STATUS_SIGLAS.get(status.upper(), status)


def _indice_periodo_atual(hoje: date) -> int:
    """Indice da aba do mes corrente em NOMES_PERIODOS (padrao: dezembro/2026)."""
    if hoje.year == ANO_FINAL and ANO_INICIAL <= hoje.year <= ANO_FINAL:
        return hoje.month
    return 0


def _carregar_aba(aba_selecionada: str, ano: int, mes: int) -> pd.DataFrame:
    """Carrega a aba; se nao existir, cria a partir da equipe cadastrada."""
    try:
        return carregar_planilha(aba_selecionada)
    except WorksheetNotFound:
        pass
    try:
        df = criar_aba_mensal(ano, mes)
        st.success(f"Aba '{aba_selecionada}' criada com a equipe cadastrada.")
        return df
    except Exception as create_exc:  # noqa: BLE001 - erro exibido ao usuario
        st.error(f"Não foi possível criar a aba '{aba_selecionada}': {create_exc}")
        st.stop()


def _aplicar_lote(
    df_original: pd.DataFrame,
    aba_selecionada: str,
    filtro_monitor: list[str],
    dia_lote: str,
    sobrescrever: bool,
    status_lote: str,
) -> None:
    """Lanca um status para o time filtrado (vazios ou todos, conforme flag)."""
    try:
        df_temp = df_original.copy()
        cond_monitor = df_temp["Monitor"].isin(filtro_monitor)
        if sobrescrever:
            mascara = cond_monitor
        else:
            cond_vazio = df_temp[dia_lote].astype(str).str.strip() == ""
            mascara = cond_monitor & cond_vazio
        total = int(mascara.sum())
        if total == 0:
            st.warning("Nenhum técnico atende às condições selecionadas.")
            return
        df_temp.loc[mascara, dia_lote] = status_lote
        salvar_planilha(aba_selecionada, df_temp)
        st.success(f"Status {status_lote} lançado para {total} técnico(s) em '{dia_lote}'.")
        st.rerun()
    except Exception as exc:  # noqa: BLE001 - erro exibido ao usuario
        st.error(f"Não foi possível aplicar o status em lote: {exc}")


def _barra_lateral() -> dict:
    """Controles da sidebar: periodo, filtros, lote e manutencao das abas."""
    estado: dict = {}
    with st.sidebar:
        st.subheader("Período e equipe")
        aba_selecionada = st.selectbox(
            "Mês e ano",
            NOMES_PERIODOS,
            index=_indice_periodo_atual(date.today()),
        )
        ano_selecionado = int(aba_selecionada.rsplit(" ", 1)[1])
        mes_selecionado = ABAS_MESES.index(aba_selecionada.rsplit(" ", 1)[0]) + 1

        df_original = _carregar_aba(aba_selecionada, ano_selecionado, mes_selecionado)
        colunas_fixas = [c for c in df_original.columns if c in IDENTITY_COLUMNS]
        colunas_dias = [c for c in df_original.columns if c not in IDENTITY_COLUMNS]

        monitores = sorted(
            monitor
            for monitor in df_original["Monitor"].unique().tolist()
            if str(monitor).strip()
        )
        filtro_monitor = st.multiselect("Filtrar por Monitor", monitores, default=monitores)
        busca_tec = st.text_input("Buscar Técnico ou RE", placeholder="Ex.: João ou 123456")

        st.divider()
        st.subheader("Lançamento rápido")
        hoje = date.today()
        dia_padrao = (
            hoje.day
            if (ano_selecionado, mes_selecionado) == (hoje.year, hoje.month)
            else 1
        )
        dia_label = f"{dia_padrao}/{MESES_ABREVIA[mes_selecionado - 1]}"
        indice_dia = (
            colunas_dias.index(dia_label) if dia_label in colunas_dias else 0
        )

        if colunas_dias:
            dia_lote = st.selectbox("Data para Preencher", colunas_dias, index=indice_dia)
            sobrescrever = st.checkbox("Sobrescrever status já preenchidos", value=False)
            status_lote = st.selectbox("Status em lote", STATUS_OPCOES[1:])
            if st.button("Aplicar status ao time filtrado", icon=":material/bolt:", width="stretch"):
                _aplicar_lote(
                    df_original, aba_selecionada, filtro_monitor,
                    dia_lote, sobrescrever, status_lote,
                )

        st.divider()
        if st.button("Recarregar da planilha", icon=":material/refresh:", width="stretch"):
            st.rerun()

        if st.button("Criar abas de dezembro/2026 a dezembro/2027", width="stretch"):
            _criar_todas_as_abas()

    estado.update(
        aba_selecionada=aba_selecionada,
        df_original=df_original,
        colunas_fixas=colunas_fixas,
        colunas_dias=colunas_dias,
        filtro_monitor=filtro_monitor,
        busca_tec=busca_tec,
        indice_dia=indice_dia if colunas_dias else 0,
    )
    return estado


def _criar_todas_as_abas() -> None:
    criadas = 0
    existentes = 0
    try:
        for ano, mes in PERIODOS:
            nome_aba = f"{ABAS_MESES[mes - 1]} {ano}"
            try:
                carregar_planilha(nome_aba)
                existentes += 1
                continue
            except WorksheetNotFound:
                criar_aba_mensal(ano, mes)
            criadas += 1
        st.success(f"{criadas} aba(s) criada(s); {existentes} já existia(m).")
        st.rerun()
    except Exception as create_exc:  # noqa: BLE001 - erro exibido ao usuario
        st.error(f"Não foi possível criar todas as abas: {create_exc}")


def _filtrar(df_original: pd.DataFrame, estado: dict) -> pd.DataFrame:
    df_filtrado = df_original[df_original["Monitor"].isin(estado["filtro_monitor"])].reset_index(drop=True)
    if estado["busca_tec"]:
        termo = estado["busca_tec"].strip().upper()
        df_filtrado = df_filtrado[
            df_filtrado["Técnico"].str.upper().str.contains(termo, regex=False, na=False)
            | df_filtrado["RE"].str.upper().str.contains(termo, regex=False, na=False)
        ].reset_index(drop=True)
    return df_filtrado


def _indicadores_dia(df_filtrado: pd.DataFrame, colunas_dias: list[str], indice_dia: int) -> None:
    if not colunas_dias:
        return
    dia_ref = st.selectbox("Dia de Referência para Indicadores", colunas_dias, index=indice_dia)
    contagem = df_filtrado[dia_ref].astype(str).str.strip().value_counts()
    preenchidos = int(contagem.sum() - contagem.get("", 0))
    total_tecnicos = len(df_filtrado)
    percentual = round((preenchidos / total_tecnicos * 100), 1) if total_tecnicos else 0

    grade_kpis(
        [
            (f"Ativos ({dia_ref})", str(int(contagem.get("ATIVO", 0))), "green"),
            (f"Faltas ({dia_ref})", str(int(contagem.get("FALTA", 0))), "red"),
            (f"Atestados ({dia_ref})", str(int(contagem.get("ATESTADO", 0))), "orange"),
            (
                f"Folga / Trein. ({dia_ref})",
                str(int(contagem.get("FOLGA", 0) + contagem.get("TREINAMENTO", 0))),
                "blue",
            ),
            (f"Inop. ({dia_ref})", str(int(contagem.get("INOP.", 0))), "navy"),
            ("Preenchimento", f"{percentual:.1f}%", "navy"),
        ]
    )
    st.progress(percentual / 100 if percentual else 0.0)


def _grade_diaria(estado: dict, df_filtrado: pd.DataFrame) -> None:
    st.info(
        "Clique diretamente em qualquer célula de data para abrir o pop-up de preenchimento.",
        icon=":material/touch_app:",
    )
    colunas_dias = estado["colunas_dias"]
    colunas_fixas = estado["colunas_fixas"]
    df_exibicao = df_filtrado.copy()
    subset_dias = pd.IndexSlice[:, colunas_dias]
    subset_fixas = pd.IndexSlice[:, [c for c in colunas_fixas if c in df_exibicao.columns]]
    estilizador = (
        df_exibicao.style
        .map(colorir_status, subset=subset_dias)
        .format(abreviar_status, subset=subset_dias)
        .set_table_styles(
            [
                {
                    "selector": "th",
                    "props": [
                        ("background-color", "#012869"),
                        ("color", "#FFFFFF"),
                        ("font-weight", "700"),
                        ("border-bottom", "3px solid #F37C04"),
                        ("padding", "8px 10px"),
                        ("text-align", "center"),
                    ],
                },
                {
                    "selector": "td",
                    "props": [
                        ("border-bottom", "1px solid #E6EDF5"),
                        ("padding", "6px 10px"),
                    ],
                },
            ],
            overwrite=False,
        )
    )
    if colunas_fixas:
        estilizador = estilizador.set_properties(
            subset=subset_fixas,
            **{"background-color": "#F8FAFF", "color": "#0F2747", "font-weight": "600"},
        )

    evento = st.dataframe(
        estilizador,
        hide_index=True,
        height=560,
        on_select="rerun",
        selection_mode="single-cell",
        key=f"tabela_clique_{estado['aba_selecionada']}",
        alt=f"Grade diária de lançamentos da equipe em {estado['aba_selecionada']}",
    )

    celulas_selecionadas = evento.selection.cells
    if not celulas_selecionadas:
        return
    linha_idx, coluna_selecionada = celulas_selecionadas[0]
    coluna_nome = encontrar_nome_coluna(df_filtrado, colunas_dias, coluna_selecionada)
    if coluna_nome is None:
        st.toast("Selecione uma coluna de data (ex: 1/dez., 2/dez.) para editar o status.", icon="ℹ️")
        return
    if linha_idx >= len(df_filtrado):
        st.toast("Seleção fora do intervalo atual.", icon="⚠️")
        st.stop()
    registro = df_filtrado.iloc[linha_idx]
    abrir_popup_edicao(
        aba=estado["aba_selecionada"],
        df_completo=estado["df_original"],
        re_tec=registro["RE"],
        nome_tec=registro["Técnico"],
        monitor_tec=registro["Monitor"],
        dia_col=coluna_nome,
        status_atual=registro[coluna_nome],
    )


def _resumo_por_tecnico(estado: dict, df_filtrado: pd.DataFrame) -> None:
    colunas_fixas = estado["colunas_fixas"]
    colunas_dias = estado["colunas_dias"]
    aba_selecionada = estado["aba_selecionada"]
    df_longo = df_filtrado.melt(
        id_vars=colunas_fixas,
        value_vars=colunas_dias,
        var_name="Dia",
        value_name="Status",
    )
    df_longo["Status"] = df_longo["Status"].fillna("").astype(str).str.strip()
    df_longo = df_longo[df_longo["Status"] != ""]
    if df_longo.empty:
        st.info("Nenhum status preenchido nesta aba.")
        return

    resumo = (
        df_longo.pivot_table(
            index=colunas_fixas,
            columns="Status",
            values="Dia",
            aggfunc="count",
            fill_value=0,
        )
        .reset_index()
    )
    for status in STATUS_OPCOES[1:]:
        if status not in resumo.columns:
            resumo[status] = 0
    resumo["Total lançado"] = resumo[[s for s in STATUS_OPCOES[1:] if s in resumo]].sum(axis=1)

    styled_resumo = resumo.style.set_table_styles(
        [
            {
                "selector": "th",
                "props": [
                    ("background-color", "#012869"),
                    ("color", "#FFFFFF"),
                    ("font-weight", "700"),
                    ("border-bottom", "3px solid #F37C04"),
                    ("padding", "8px 10px"),
                ],
            },
            {
                "selector": "td",
                "props": [("border-bottom", "1px solid #E6EDF5"), ("padding", "7px 10px")],
            },
        ],
        overwrite=False,
    )
    for status in STATUS_OPCOES[1:]:
        if status in resumo.columns:
            bg, fg = STATUS_CORES[status]
            styled_resumo = styled_resumo.set_properties(
                subset=pd.IndexSlice[:, [status]],
                **{
                    "background-color": bg,
                    "color": fg,
                    "font-weight": "700",
                    "text-align": "center",
                },
            )
    if "Total lançado" in resumo.columns:
        styled_resumo = styled_resumo.set_properties(
            subset=pd.IndexSlice[:, ["Total lançado"]],
            **{
                "background-color": "#EEF4FF",
                "color": "#012869",
                "font-weight": "800",
                "text-align": "center",
            },
        )
    fixed_present = [c for c in colunas_fixas if c in resumo.columns]
    if fixed_present:
        styled_resumo = styled_resumo.set_properties(
            subset=pd.IndexSlice[:, fixed_present],
            **{"background-color": "#F8FAFF", "color": "#0F2747", "font-weight": "600"},
        )
    st.dataframe(
        styled_resumo,
        hide_index=True,
        alt=f"Resumo dos status lançados por técnico em {aba_selecionada}",
    )
    download_csv(
        "Baixar resumo em CSV",
        resumo,
        f"resumo_diario_bordo_{aba_selecionada.lower()}.csv",
    )


def render_diario_bordo_page() -> None:
    """Diário de Bordo: indicadores do dia + Resumo/Detalhe (grade clicável)."""
    estado = _barra_lateral()
    df_filtrado = _filtrar(estado["df_original"], estado)

    st.caption(f"{len(df_filtrado)} técnico(s) exibido(s)")
    _indicadores_dia(df_filtrado, estado["colunas_dias"], estado["indice_dia"])

    resumo_tab, detalhe_tab = st.tabs(
        [
            ":material/analytics: Resumo",
            ":material/groups: Detalhe",
        ]
    )
    with detalhe_tab:
        _grade_diaria(estado, df_filtrado)
    with resumo_tab:
        _resumo_por_tecnico(estado, df_filtrado)

