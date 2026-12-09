from datetime import date

import pandas as pd

import streamlit as st
from streamlit_gsheets import GSheetsConnection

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

STATUS_OPCOES = [
    "",
    "ATIVO",
    "FALTA",
    "ATESTADO",
    "FOLGA",
    "TREINAMENTO",
    "INOP.",
]

st.title("📋 Diário de Bordo — Clique na Célula para Lançar")

conn = st.connection("gsheets", type=GSheetsConnection)

FIXED_COLUMNS = ["RE", "Técnico", "Monitor"]


def carregar_planilha(nome_aba: str) -> pd.DataFrame:
    df = conn.read(
        spreadsheet=SPREADSHEET_URL,
        worksheet=nome_aba,
        ttl=30,
    )
    df = df.dropna(how="all").copy()

    missing = [column for column in FIXED_COLUMNS if column not in df.columns]
    if missing:
        raise ValueError(
            "Colunas obrigatórias ausentes: " + ", ".join(missing)
        )

    df[FIXED_COLUMNS] = df[FIXED_COLUMNS].fillna("").astype(str)
    df["RE"] = df["RE"].str.strip().str.replace(r"\.0$", "", regex=True)
    df["Técnico"] = df["Técnico"].str.strip()
    df["Monitor"] = df["Monitor"].str.strip()

    day_columns = [column for column in df.columns if column not in FIXED_COLUMNS]
    for column in day_columns:
        df[column] = df[column].fillna("").astype(str).str.strip()
    return df


def salvar_planilha(nome_aba: str, df_atualizado: pd.DataFrame) -> None:
    conn.update(
        spreadsheet=SPREADSHEET_URL,
        worksheet=nome_aba,
        data=df_atualizado,
    )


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
    if col_salvar.button("💾 Salvar no Sheets", type="primary", use_container_width=True):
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

    if col_cancelar.button("Cancelar", use_container_width=True):
        st.rerun()


# --- ESTILO VISUAL DAS CÉLULAS ---
def colorir_status(val):
    cores = {
        "ATIVO": "background-color: #d4edda; color: #155724; font-weight: bold;",
        "FALTA": "background-color: #f8d7da; color: #721c24; font-weight: bold;",
        "ATESTADO": "background-color: #fff3cd; color: #856404; font-weight: bold;",
        "FOLGA": "background-color: #d1ecf1; color: #0c5460; font-weight: bold;",
        "TREINAMENTO": "background-color: #e2e3e5; color: #383d41; font-weight: bold;",
        "INOP.": "background-color: #f5c6cb; color: #491217; font-weight: bold;",
    }
    return cores.get(str(val).strip(), "")


# --- BARRA LATERAL ---
with st.sidebar:
    st.header("1. Período e Equipe")
    indice_mes_atual = date.today().month - 1
    aba_selecionada = st.selectbox(
        "Mês (Aba da Planilha)",
        ABAS_MESES,
        index=indice_mes_atual,
    )

    try:
        df_original = carregar_planilha(aba_selecionada)
    except Exception as exc:
        st.error(
            f"Não foi possível abrir a aba '{aba_selecionada}'. "
            f"Verifique o nome e as colunas no Google Sheets. Detalhe: {exc}"
        )
        st.stop()

    colunas_fixas = FIXED_COLUMNS.copy()
    colunas_dias = [column for column in df_original.columns if column not in colunas_fixas]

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
        hoje_label = f"{date.today().day}/{meses_abrev[date.today().month - 1]}"
        idx_hoje = colunas_dias.index(hoje_label) if hoje_label in colunas_dias else len(colunas_dias) - 1

        dia_lote = st.selectbox("Data para Preencher", colunas_dias, index=idx_hoje)
        sobrescrever = st.checkbox("Sobrescrever status já preenchidos", value=False)
        status_lote = st.selectbox("Status em lote", STATUS_OPCOES[1:])

        if st.button("⚡ Aplicar Status ao Time Filtrado", use_container_width=True):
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
    if st.button("🔄 Recarregar da Planilha", use_container_width=True):
        st.rerun()

# --- FILTRAGEM ---
df_filtrado = df_original[df_original["Monitor"].isin(filtro_monitor)].reset_index(drop=True)
if busca_tec:
    termo = busca_tec.strip().upper()
    df_filtrado = df_filtrado[
        df_filtrado["Técnico"].str.upper().str.contains(termo, regex=False)
        | df_filtrado["RE"].str.upper().str.contains(termo, regex=False)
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

# --- ABAS PRINCIPAIS ---
aba_grade, aba_resumo = st.tabs([f"📅 Grade Diária — {aba_selecionada}", "📊 Resumo por Técnico"])

with aba_grade:
    st.info("👆 **Clique diretamente em qualquer célula de data** para abrir o pop-up de preenchimento.")

    df_estilizado = df_filtrado.style.map(
        colorir_status,
        subset=colunas_dias,  # pyright: ignore[reportArgumentType]
    )

    evento = st.dataframe(
        df_estilizado,
        use_container_width=True,
        hide_index=True,
        height=560,
        on_select="rerun",
        selection_mode="single-cell",
        key=f"tabela_clique_{aba_selecionada}",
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

with aba_resumo:
    df_longo = df_filtrado.melt(
        id_vars=colunas_fixas,
        value_vars=colunas_dias,
        var_name="Dia",
        value_name="Status",
    )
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
        st.dataframe(resumo, use_container_width=True, hide_index=True)
        st.download_button(
            "⬇️ Baixar resumo em CSV",
            data=resumo.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"resumo_diario_bordo_{aba_selecionada.lower()}.csv",
            mime="text/csv",
            use_container_width=True,
        )
    else:
        st.info("Nenhum status preenchido nesta aba.")