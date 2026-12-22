"""Página Diário de Bordo (lançamento de status da equipe via planilha)."""

import calendar
from datetime import date

import gspread
from gspread.exceptions import WorksheetNotFound
from gspread_dataframe import set_with_dataframe
from gspread_formatting.dataframe import format_with_dataframe
import pandas as pd

import streamlit as st

FIXED_COLUMNS = ["RE", "Técnico", "Monitor"]
IDENTITY_COLUMNS = ["Login", *FIXED_COLUMNS]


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
    mes_abrev = (
        "jan.", "fev.", "mar.", "abr.", "mai.", "jun.",
        "jul.", "ago.", "set.", "out.", "nov.", "dez.",
    )[mes - 1]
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
    cores = {
        "ATIVO": "background-color: #DCFCE7; color: #166534; font-weight: 700; text-align: center;",
        "FALTA": "background-color: #FEE2E2; color: #B91C1C; font-weight: 700; text-align: center;",
        "ATESTADO": "background-color: #FEF3C7; color: #B45309; font-weight: 700; text-align: center;",
        "FOLGA": "background-color: #DBEAFE; color: #1D4ED8; font-weight: 700; text-align: center;",
        "TREINAMENTO": "background-color: #EDE9FE; color: #6D28D9; font-weight: 700; text-align: center;",
        "INOP.": "background-color: #FFE4E6; color: #BE123C; font-weight: 700; text-align: center;",
        "SUSPENSÃO": "background-color: #F1F5F9; color: #475569; font-weight: 700; text-align: center;",
        "SUSPENSAO": "background-color: #F1F5F9; color: #475569; font-weight: 700; text-align: center;",
        "LICENÇA": "background-color: #FFEDD5; color: #C2410C; font-weight: 700; text-align: center;",
        "LICENCA": "background-color: #FFEDD5; color: #C2410C; font-weight: 700; text-align: center;",
        "FÉRIAS": "background-color: #CCFBF1; color: #0F766E; font-weight: 700; text-align: center;",
        "FERIAS": "background-color: #CCFBF1; color: #0F766E; font-weight: 700; text-align: center;",
        "": "background-color: #FFFFFF; color: #CBD5E1; text-align: center;",
    }
    status = str(val).strip().upper()
    return cores.get(status, "background-color: #F8FAFC; color: #334155; text-align: center;")


def abreviar_status(val):
    status = str(val).strip()
    return STATUS_SIGLAS.get(status.upper(), status)


def render_diario_bordo_page() -> None:
    st.markdown(
        """
        <style>
        [data-testid="stMetric"] {
            background: #f8fafc;
            border: 1px solid #d7e1ee;
            border-radius: 12px;
            padding: 12px 14px;
        }
        [data-testid="stDataFrame"] {
            border: 1px solid #d7e1ee;
            border-radius: 12px;
            overflow: hidden;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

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

    ANO_INICIAL = 2026
    ANO_FINAL = 2027
    PERIODO_MENSAL = [(ANO_INICIAL, 12)] + [
        (ANO_FINAL, mes) for mes in range(1, 13)
    ]
    NOME_ABAS_PERIODO = [
        f"{ABAS_MESES[mes - 1]} {ano}"
        for ano, mes in PERIODO_MENSAL
    ]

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

    st.title("📋 Diário de Bordo — Clique na Célula para Lançar")


    # --- BARRA LATERAL ---
    with st.sidebar:
        st.header("1. Período e Equipe")
        hoje = date.today()
        indice_atual = 0
        if ANO_INICIAL <= hoje.year <= ANO_FINAL:
            if hoje.year == ANO_INICIAL and hoje.month == 12:
                indice_atual = 0
            elif hoje.year == ANO_FINAL:
                indice_atual = hoje.month

        aba_selecionada = st.selectbox(
            "Mês e ano",
            NOME_ABAS_PERIODO,
            index=indice_atual,
        )
        ano_selecionado = int(aba_selecionada.rsplit(" ", 1)[1])
        mes_selecionado = ABAS_MESES.index(aba_selecionada.rsplit(" ", 1)[0]) + 1

        try:
            df_original = carregar_planilha(aba_selecionada)
        except WorksheetNotFound:
            try:
                df_original = criar_aba_mensal(ano_selecionado, mes_selecionado)
                st.success(f"Aba '{aba_selecionada}' criada com a equipe cadastrada.")
            except Exception as create_exc:
                st.error(f"Não foi possível criar a aba '{aba_selecionada}': {create_exc}")
                st.stop()

        colunas_fixas = [
            column for column in df_original.columns if column in IDENTITY_COLUMNS
        ]
        colunas_dias = [
            column for column in df_original.columns if column not in IDENTITY_COLUMNS
        ]

        monitores = sorted(
            monitor
            for monitor in df_original["Monitor"].unique().tolist()
            if str(monitor).strip()
        )
        filtro_monitor = st.multiselect("Filtrar por Monitor", monitores, default=monitores)
        busca_tec = st.text_input("Buscar Técnico ou RE", placeholder="Ex.: João ou 123456")

        st.divider()
        st.header("2. Lançamento Rápido")
        idx_hoje = 0
        if colunas_dias:
            meses_abrev = [
                "jan.", "fev.", "mar.", "abr.", "mai.", "jun.",
                "jul.", "ago.", "set.", "out.", "nov.", "dez.",
            ]
            hoje = date.today()
            dia_padrao = (
                hoje.day
                if (ano_selecionado, mes_selecionado) == (hoje.year, hoje.month)
                else 1
            )
            dia_label = f"{dia_padrao}/{meses_abrev[mes_selecionado - 1]}"
            idx_hoje = colunas_dias.index(dia_label) if dia_label in colunas_dias else 0

            dia_lote = st.selectbox("Data para Preencher", colunas_dias, index=idx_hoje)
            sobrescrever = st.checkbox("Sobrescrever status já preenchidos", value=False)
            status_lote = st.selectbox("Status em lote", STATUS_OPCOES[1:])

            if st.button("Aplicar status ao time filtrado", icon=":material/bolt:", width="stretch"):
                try:
                    df_temp = df_original.copy()
                    cond_mon = df_temp["Monitor"].isin(filtro_monitor)
                    if sobrescrever:
                        mascara = cond_mon
                    else:
                        cond_vazio = df_temp[dia_lote].astype(str).str.strip() == ""
                        mascara = cond_mon & cond_vazio

                    total = int(mascara.sum())
                    if total == 0:
                        st.warning("Nenhum técnico atende às condições selecionadas.")
                    else:
                        df_temp.loc[mascara, dia_lote] = status_lote
                        salvar_planilha(aba_selecionada, df_temp)
                        st.success(
                            f"Status {status_lote} lançado para {total} técnico(s) em '{dia_lote}'."
                        )
                        st.rerun()
                except Exception as exc:
                    st.error(f"Não foi possível aplicar o status em lote: {exc}")

        st.divider()
        if st.button("Recarregar da planilha", icon=":material/refresh:", width="stretch"):
            st.rerun()

        if st.button("Criar abas de dezembro/2026 a dezembro/2027", width="stretch"):
            criadas = 0
            existentes = 0
            try:
                for ano, mes in PERIODO_MENSAL:
                    nome_aba = f"{ABAS_MESES[mes - 1]} {ano}"
                    try:
                        carregar_planilha(nome_aba)
                        existentes += 1
                        continue
                    except WorksheetNotFound:
                        criar_aba_mensal(ano, mes)
                    criadas += 1
                st.success(
                    f"{criadas} aba(s) criada(s); {existentes} já existia(m)."
                )
                st.rerun()
            except Exception as create_exc:
                st.error(f"Não foi possível criar todas as abas: {create_exc}")

    # --- FILTRAGEM ---
    df_filtrado = df_original[df_original["Monitor"].isin(filtro_monitor)].reset_index(drop=True)
    if busca_tec:
        termo = busca_tec.strip().upper()
        df_filtrado = df_filtrado[
            df_filtrado["Técnico"].str.upper().str.contains(termo, regex=False, na=False)
            | df_filtrado["RE"].str.upper().str.contains(termo, regex=False, na=False)
        ].reset_index(drop=True)

    st.caption(f"{len(df_filtrado)} técnico(s) exibido(s)")

    # --- INDICADORES DO DIA ---
    if colunas_dias:
        dia_ref = st.selectbox("Dia de Referência para Indicadores", colunas_dias, index=idx_hoje)
        contagem = df_filtrado[dia_ref].astype(str).str.strip().value_counts()
        preenchidos = int(contagem.sum() - contagem.get("", 0))
        total_tecnicos = len(df_filtrado)
        percentual = round((preenchidos / total_tecnicos * 100), 1) if total_tecnicos else 0

        c1, c2, c3, c4, c5, c6 = st.columns(6)
        c1.metric(f"Ativos ({dia_ref})", int(contagem.get("ATIVO", 0)))
        c2.metric(f"Faltas ({dia_ref})", int(contagem.get("FALTA", 0)))
        c3.metric(f"Atestados ({dia_ref})", int(contagem.get("ATESTADO", 0)))
        c4.metric(f"Folga / Trein. ({dia_ref})", int(contagem.get("FOLGA", 0) + contagem.get("TREINAMENTO", 0)))
        c5.metric(f"Inop. ({dia_ref})", int(contagem.get("INOP.", 0)))
        c6.metric("Preenchimento", f"{percentual:.1f}%")
        st.progress(percentual / 100 if percentual else 0.0)

    st.divider()

    # --- ABAS PRINCIPAIS (padrão Resumo + Detalhe) ---
    # Os indicadores do dia acima ficam sempre visíveis; a aba Resumo traz o
    # resumo por técnico e a aba Detalhe, a grade diária interativa.
    resumo_tab, detalhe_tab = st.tabs(
        [
            ":material/analytics: Resumo",
            ":material/groups: Detalhe",
        ]
    )

    with detalhe_tab:
        st.info(
            "Clique diretamente em qualquer célula de data para abrir o pop-up de preenchimento.",
            icon=":material/touch_app:",
        )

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
                            ("font-size", "12px"),
                            ("text-align", "center"),
                        ],
                    },
                    {
                        "selector": "td",
                        "props": [
                            ("border-bottom", "1px solid #E6EDF5"),
                            ("border-right", "1px solid #F1F5F9"),
                            ("padding", "6px 10px"),
                            ("font-size", "12px"),
                        ],
                    },
                ],
                overwrite=False,
            )
        )
        if colunas_fixas:
            estilizador = estilizador.set_properties(
                subset=subset_fixas,
                **{
                    "background-color": "#F8FAFF",
                    "color": "#0F2747",
                    "font-weight": "600",
                },
            )

        evento = st.dataframe(
            estilizador,
            hide_index=True,
            height=560,
            on_select="rerun",
            selection_mode="single-cell",
            key=f"tabela_clique_{aba_selecionada}",
            alt=f"Grade diária de lançamentos da equipe em {aba_selecionada}",
        )

        # Verifica se o usuário clicou em alguma célula
        celulas_selecionadas = evento.selection.cells
        if celulas_selecionadas:
            linha_idx, coluna_selecionada = celulas_selecionadas[0]
            coluna_nome = encontrar_nome_coluna(
                df_filtrado,
                colunas_dias,
                coluna_selecionada,
            )

            if coluna_nome is not None:
                if linha_idx >= len(df_filtrado):
                    st.toast("Seleção fora do intervalo atual.", icon="⚠️")
                    st.stop()
                registro = df_filtrado.iloc[linha_idx]
                abrir_popup_edicao(
                    aba=aba_selecionada,
                    df_completo=df_original,
                    re_tec=registro["RE"],
                    nome_tec=registro["Técnico"],
                    monitor_tec=registro["Monitor"],
                    dia_col=coluna_nome,
                    status_atual=registro[coluna_nome],
                )
            else:
                st.toast("Selecione uma coluna de data (ex: 1/dez., 2/dez.) para editar o status.", icon="ℹ️")

    with resumo_tab:
        df_longo = df_filtrado.melt(
            id_vars=colunas_fixas,
            value_vars=colunas_dias,
            var_name="Dia",
            value_name="Status",
        )
        df_longo["Status"] = df_longo["Status"].fillna("").astype(str).str.strip()
        df_longo = df_longo[df_longo["Status"] != ""]

        if not df_longo.empty:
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
            color_map = {
                "ATIVO": ("#DCFCE7", "#166534"),
                "FALTA": ("#FEE2E2", "#B91C1C"),
                "ATESTADO": ("#FEF3C7", "#B45309"),
                "FOLGA": ("#DBEAFE", "#1D4ED8"),
                "TREINAMENTO": ("#EDE9FE", "#6D28D9"),
                "INOP.": ("#FFE4E6", "#BE123C"),
            }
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
                        "props": [
                            ("border-bottom", "1px solid #E6EDF5"),
                            ("padding", "7px 10px"),
                        ],
                    },
                ],
                overwrite=False,
            )
            for status, (bg, fg) in color_map.items():
                if status in resumo.columns:
                    styled_resumo = styled_resumo.set_properties(
                        subset=pd.IndexSlice[:, [status]],
                        **{"background-color": bg, "color": fg, "font-weight": "700", "text-align": "center"},
                    )
            if "Total lançado" in resumo.columns:
                styled_resumo = styled_resumo.set_properties(
                    subset=pd.IndexSlice[:, ["Total lançado"]],
                    **{"background-color": "#EEF4FF", "color": "#012869", "font-weight": "800", "text-align": "center"},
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
            st.download_button(
                "Baixar resumo em CSV",
                data=resumo.to_csv(index=False).encode("utf-8-sig"),
                file_name=f"resumo_diario_bordo_{aba_selecionada.lower()}.csv",
                mime="text/csv",
                icon=":material/download:",
                width="stretch",
            )
        else:
            st.info("Nenhum status preenchido nesta aba.")
