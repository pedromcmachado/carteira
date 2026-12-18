from datetime import date
import hmac
import traceback
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import streamlit as st

from motor_carteira import (
    atualizar_transacao,
    calcular_carteira,
    calcular_rentabilidade_anual,
    calcular_variacao_diaria_carteira,
    eliminar_transacao,
    inserir_transacao,
    ler_transacoes,
    normalizar_moeda,
    obter_cliente_supabase,
    obter_password_app,
)


st.set_page_config(
    page_title="Painel da Carteira de Investimentos",
    page_icon="📈",
    layout="wide",
)

# --- Estilo visual estilo Dashboard ---
st.markdown(
    """
    <style>
    .block-container {
        padding-top: 1.6rem;
        padding-bottom: 2rem;
    }
    div[data-testid="stMetric"] {
        background-color: rgba(148, 163, 184, 0.08);
        border: 1px solid rgba(148, 163, 184, 0.22);
        border-radius: 12px;
        padding: 14px 16px;
        box-shadow: 0 1px 3px rgba(0, 0, 0, 0.04);
    }
    div[data-testid="stMetric"] label {
        font-size: 0.82rem;
        opacity: 0.8;
    }
    div[data-testid="stMetricValue"] {
        font-size: 1.45rem;
        font-weight: 700;
    }
    .dash-card-title {
        font-size: 0.98rem;
        font-weight: 600;
        margin-bottom: 0.35rem;
        letter-spacing: -0.01em;
    }
    .dash-card-sub {
        font-size: 0.78rem;
        opacity: 0.7;
        margin-bottom: 0.6rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

ATIVAR_PASSWORD = False


# --- Proteção por palavra-passe ---
if ATIVAR_PASSWORD:
    password_correta = obter_password_app()

    if "autenticado" not in st.session_state:
        st.session_state["autenticado"] = False

    if not password_correta:
        st.warning(
            "A proteção por palavra-passe está ativa no código, mas `APP_PASSWORD` ainda não foi configurada "
            "nos Secrets do Streamlit Cloud nem no ficheiro `.env`."
        )
        st.stop()

    if not st.session_state["autenticado"]:
        st.title("Painel da Carteira de Investimentos")
        st.subheader("Acesso restrito")
        with st.form("form_login"):
            senha_inserida = st.text_input("Palavra-passe", type="password")
            entrar = st.form_submit_button("Entrar")

        if entrar:
            if hmac.compare_digest(senha_inserida, password_correta):
                st.session_state["autenticado"] = True
                st.rerun()
            else:
                st.error("Palavra-passe incorreta.")
        st.stop()


@st.cache_data(ttl=120)
def carregar_dados_carteira():
    supabase = obter_cliente_supabase()
    transacoes = ler_transacoes(supabase)
    resumo = calcular_carteira(transacoes)
    df_variacao = calcular_variacao_diaria_carteira(transacoes)
    df_anual = calcular_rentabilidade_anual(df_variacao)
    return transacoes, resumo, df_variacao, df_anual


try:
    transacoes, resumo, df_variacao_carteira, df_rentabilidade_anual = carregar_dados_carteira()
except Exception as e:
    st.error(f"Ocorreu um problema ao carregar os dados: {e}")
    st.code(traceback.format_exc())
    st.stop()


# --- Barra lateral ---
with st.sidebar:
    st.markdown("### Controlo do Painel")
    if st.button("🔄 Atualizar cotações agora", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

    st.divider()
    posicoes_lista = resumo.get("posicoes", [])
    ativas_qtd = sum(1 for p in posicoes_lista if p.get("Quantidade", 0) > 0)
    st.metric("Ativos em carteira", ativas_qtd)
    st.metric("Total de movimentos", len(transacoes))

    if ATIVAR_PASSWORD:
        st.divider()
        if st.button("Terminar sessão", use_container_width=True):
            st.session_state["autenticado"] = False
            st.rerun()


# --- Cabeçalho ---
st.title("Painel da Carteira de Investimentos")
st.caption("Visão consolidada em EUR • Cotações Yahoo Finance • Base de dados Supabase")

for aviso in resumo.get("avisos", []):
    st.warning(aviso)


# --- Cartões de Métricas Globais ---
col_m1, col_m2, col_m3, col_m4, col_m5, col_m6 = st.columns(6)
col_m1.metric("Valor atual", f"{resumo['valor_atual']:,.2f} €".replace(",", " "))
col_m2.metric("Custo total", f"{resumo['custo_total']:,.2f} €".replace(",", " "))
col_m3.metric(
    "Lucro / Prejuízo",
    f"{resumo['lucro_total']:+,.2f} €".replace(",", " "),
    f"{resumo['rentabilidade_pct']:+.2f}%",
)
col_m4.metric("Mais-valias realizadas", f"{resumo.get('mais_valias_realizadas', 0.0):+,.2f} €".replace(",", " "))
col_m5.metric("Dividendos", f"{resumo['total_dividendos']:,.2f} €".replace(",", " "))
col_m6.metric("Taxa EUR/USD", f"{resumo['taxa_eur_usd']:.4f}")

st.markdown("<div style='height: 0.6rem;'></div>", unsafe_allow_html=True)

tab_resumo, tab_nova, tab_gerir, tab_importar = st.tabs(
    ["📊 Dashboard & Posições", "➕ Nova transação", "✏️ Editar / Apagar", "📥 Importar Excel"]
)


# --- Funções auxiliares para gráficos estilo Dashboard ---
PALETA_DASH = [
    "#2563EB",
    "#0D9488",
    "#7C3AED",
    "#D97706",
    "#0284C7",
    "#DB2777",
    "#4F46E5",
    "#059669",
    "#EA580C",
    "#64748B",
]


def configurar_eixos_limpos(ax):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#CBD5E1")
    ax.spines["bottom"].set_color("#CBD5E1")
    ax.tick_params(colors="#334155", labelsize=9)


# --- Separador 1: Dashboard & Posições ---
with tab_resumo:
    if resumo["posicoes"]:
        df_posicoes = pd.DataFrame(resumo["posicoes"])
        total_val_carteira = float(df_posicoes["Valor atual (€)"].sum())

        if total_val_carteira > 0:
            df_posicoes["Peso (%)"] = (df_posicoes["Valor atual (€)"] / total_val_carteira * 100).round(2)
        else:
            df_posicoes["Peso (%)"] = 0.0

        df_ativas = (
            df_posicoes[df_posicoes["Quantidade"] > 0]
            .sort_values("Valor atual (€)", ascending=False)
            .reset_index(drop=True)
        )

        if not df_ativas.empty:
            row1_col1, row1_col2 = st.columns([1.05, 1.35], gap="medium")

            with row1_col1:
                with st.container(border=True):
                    st.markdown('<div class="dash-card-title">Alocação da Carteira</div>', unsafe_allow_html=True)
                    st.markdown('<div class="dash-card-sub">Distribuição percentual por ativo em carteira</div>', unsafe_allow_html=True)

                    df_donut = df_ativas[df_ativas["Valor atual (€)"] > 0].copy()
                    if not df_donut.empty:
                        if len(df_donut) > 7:
                            principais = df_donut[df_donut["Peso (%)"] >= 2.5].copy()
                            outros = df_donut[df_donut["Peso (%)"] < 2.5]
                            if not outros.empty:
                                linha_outros = pd.DataFrame(
                                    [
                                        {
                                            "Ativo": f"Outros ({len(outros)})",
                                            "Valor atual (€)": outros["Valor atual (€)"].sum(),
                                            "Peso (%)": outros["Peso (%)"].sum(),
                                        }
                                    ]
                                )
                                df_donut = pd.concat([principais, linha_outros], ignore_index=True)

                        labels_donut = df_donut["Ativo"].tolist()
                        vals_donut = df_donut["Valor atual (€)"].tolist()
                        pesos_donut = df_donut["Peso (%)"].tolist()
                        cores_donut = [PALETA_DASH[i % len(PALETA_DASH)] for i in range(len(labels_donut))]

                        fig_donut, ax_donut = plt.subplots(figsize=(5.4, 3.8), dpi=130)
                        fig_donut.patch.set_alpha(0.0)
                        ax_donut.patch.set_alpha(0.0)

                        wedges, _ = ax_donut.pie(
                            vals_donut,
                            startangle=90,
                            counterclock=False,
                            colors=cores_donut,
                            wedgeprops={"width": 0.38, "edgecolor": "white", "linewidth": 2},
                        )

                        ax_donut.text(
                            0,
                            0.06,
                            "TOTAL",
                            ha="center",
                            va="center",
                            fontsize=8,
                            fontweight="bold",
                            color="#64748B",
                        )
                        ax_donut.text(
                            0,
                            -0.10,
                            f"{total_val_carteira:,.0f} €".replace(",", " "),
                            ha="center",
                            va="center",
                            fontsize=12.5,
                            fontweight="bold",
                            color="#0F172A",
                        )

                        legend_labels = [
                            f"{lbl}  •  {peso:.1f}% ({val:,.0f} €)".replace(",", " ")
                            for lbl, peso, val in zip(labels_donut, pesos_donut, vals_donut)
                        ]
                        ax_donut.legend(
                            wedges,
                            legend_labels,
                            loc="center left",
                            bbox_to_anchor=(0.92, 0.5),
                            frameon=False,
                            fontsize=8.3,
                        )
                        ax_donut.axis("equal")
                        fig_donut.tight_layout()
                        st.pyplot(fig_donut)
                        plt.close(fig_donut)
                    else:
                        st.info("Sem valor atual positivo para desenhar alocação.")

            with row1_col2:
                with st.container(border=True):
                    st.markdown('<div class="dash-card-title">Capital Investido vs. Valor Atual</div>', unsafe_allow_html=True)
                    st.markdown('<div class="dash-card-sub">Comparação direta por ativo (€)</div>', unsafe_allow_html=True)

                    df_comp = df_ativas.iloc[::-1].copy()
                    ativos_comp = df_comp["Ativo"].tolist()
                    custos_comp = df_comp["Custo total (€)"].tolist()
                    valores_comp = df_comp["Valor atual (€)"].tolist()

                    y = np.arange(len(ativos_comp))
                    altura = 0.36

                    altura_fig = max(3.6, len(ativos_comp) * 0.52)
                    fig_comp, ax_comp = plt.subplots(figsize=(6.4, altura_fig), dpi=130)
                    fig_comp.patch.set_alpha(0.0)
                    ax_comp.patch.set_alpha(0.0)

                    ax_comp.barh(
                        y - altura / 2,
                        custos_comp,
                        height=altura,
                        label="Custo total",
                        color="#94A3B8",
                    )
                    bars_valor = ax_comp.barh(
                        y + altura / 2,
                        valores_comp,
                        height=altura,
                        label="Valor atual",
                        color="#2563EB",
                    )

                    max_x = max(max(custos_comp, default=0), max(valores_comp, default=0), 1)
                    ax_comp.set_xlim(0, max_x * 1.22)

                    for bar in bars_valor:
                        w = bar.get_width()
                        ax_comp.text(
                            w + max_x * 0.018,
                            bar.get_y() + bar.get_height() / 2,
                            f"{w:,.0f} €".replace(",", " "),
                            va="center",
                            ha="left",
                            fontsize=8,
                            fontweight="bold",
                            color="#1E3A8A",
                        )

                    ax_comp.set_yticks(y)
                    ax_comp.set_yticklabels(ativos_comp, fontweight="bold")
                    ax_comp.set_xlabel("Euros (€)", fontsize=8.5, color="#475569")
                    ax_comp.grid(axis="x", linestyle="--", alpha=0.35, color="#CBD5E1")
                    ax_comp.set_axisbelow(True)
                    configurar_eixos_limpos(ax_comp)
                    ax_comp.legend(loc="lower right", frameon=True, facecolor="white", edgecolor="#E2E8F0", fontsize=8.5)

                    fig_comp.tight_layout()
                    st.pyplot(fig_comp)
                    plt.close(fig_comp)

            row2_col1, row2_col2 = st.columns([1.45, 0.95], gap="medium")

            with row2_col1:
                with st.container(border=True):
                    st.markdown('<div class="dash-card-title">Rentabilidade Latente por Ativo</div>', unsafe_allow_html=True)
                    st.markdown('<div class="dash-card-sub">Ganho ou perda não realizada (€ e %)</div>', unsafe_allow_html=True)

                    df_lp = df_ativas.sort_values("Lucro/Prejuízo (€)", ascending=True).copy()
                    ativos_lp = df_lp["Ativo"].tolist()
                    lucros_lp = df_lp["Lucro/Prejuízo (€)"].tolist()
                    rents_lp = df_lp["Rentabilidade (%)"].tolist()
                    cores_lp = ["#10B981" if v >= 0 else "#EF4444" for v in lucros_lp]

                    altura_lp = max(3.3, len(ativos_lp) * 0.46)
                    fig_lp, ax_lp = plt.subplots(figsize=(6.8, altura_lp), dpi=130)
                    fig_lp.patch.set_alpha(0.0)
                    ax_lp.patch.set_alpha(0.0)

                    bars_lp = ax_lp.barh(ativos_lp, lucros_lp, height=0.56, color=cores_lp)
                    ax_lp.axvline(0, color="#475569", linewidth=1)

                    min_v = min(min(lucros_lp, default=0), 0)
                    max_v = max(max(lucros_lp, default=0), 0)
                    span = max(max_v - min_v, 10)
                    ax_lp.set_xlim(min_v - span * 0.25, max_v + span * 0.30)

                    for bar, val, pct in zip(bars_lp, lucros_lp, rents_lp):
                        desloc = span * 0.02
                        if val >= 0:
                            x_txt = val + desloc
                            alinhamento = "left"
                            cor_txt = "#065F46"
                        else:
                            x_txt = val - desloc
                            alinhamento = "right"
                            cor_txt = "#991B1B"

                        ax_lp.text(
                            x_txt,
                            bar.get_y() + bar.get_height() / 2,
                            f"{val:+,.2f} € ({pct:+.1f}%)".replace(",", " "),
                            va="center",
                            ha=alinhamento,
                            fontsize=8,
                            fontweight="bold",
                            color=cor_txt,
                        )

                    ax_lp.set_xlabel("Lucro / Prejuízo (€)", fontsize=8.5, color="#475569")
                    ax_lp.grid(axis="x", linestyle="--", alpha=0.35, color="#CBD5E1")
                    ax_lp.set_axisbelow(True)
                    configurar_eixos_limpos(ax_lp)

                    fig_lp.tight_layout()
                    st.pyplot(fig_lp)
                    plt.close(fig_lp)

            with row2_col2:
                with st.container(border=True):
                    st.markdown('<div class="dash-card-title">Exposição por Moeda</div>', unsafe_allow_html=True)
                    st.markdown('<div class="dash-card-sub">Valor atual segundo a moeda de cotação</div>', unsafe_allow_html=True)

                    df_moeda = (
                        df_ativas.groupby("Moeda mercado", as_index=False)["Valor atual (€)"]
                        .sum()
                        .sort_values("Valor atual (€)", ascending=False)
                    )
                    df_moeda = df_moeda[df_moeda["Valor atual (€)"] > 0]

                    if not df_moeda.empty:
                        moedas_lbl = df_moeda["Moeda mercado"].tolist()
                        moedas_val = df_moeda["Valor atual (€)"].tolist()
                        tot_m = sum(moedas_val)
                        cores_m = ["#2563EB" if m == "EUR" else "#0D9488" if m == "USD" else "#94A3B8" for m in moedas_lbl]

                        fig_m, ax_m = plt.subplots(figsize=(4.4, 3.4), dpi=130)
                        fig_m.patch.set_alpha(0.0)
                        ax_m.patch.set_alpha(0.0)

                        wedges_m, _ = ax_m.pie(
                            moedas_val,
                            startangle=90,
                            counterclock=False,
                            colors=cores_m,
                            wedgeprops={"width": 0.40, "edgecolor": "white", "linewidth": 2},
                        )

                        ax_m.text(0, 0, "MOEDA", ha="center", va="center", fontsize=8.5, fontweight="bold", color="#64748B")

                        leg_m = [
                            f"{m}: {v / tot_m * 100:.1f}% ({v:,.0f} €)".replace(",", " ")
                            for m, v in zip(moedas_lbl, moedas_val)
                        ]
                        ax_m.legend(
                            wedges_m,
                            leg_m,
                            loc="upper center",
                            bbox_to_anchor=(0.5, -0.02),
                            frameon=False,
                            fontsize=8.5,
                        )
                        ax_m.axis("equal")
                        fig_m.tight_layout()
                        st.pyplot(fig_m)
                        plt.close(fig_m)
                    else:
                        st.info("Sem exposição cambial calculada.")

        # --- Linha 3: Gráfico de linha com a variação da rentabilidade da carteira + Tabela anual ---
        st.markdown("<div style='height: 0.25rem;'></div>", unsafe_allow_html=True)
        row3_col1, row3_col2 = st.columns([1.65, 1.0], gap="medium")

        with row3_col1:
            with st.container(border=True):
                st.markdown(
                    '<div class="dash-card-title">Evolução da Rentabilidade da Carteira (%)</div>',
                    unsafe_allow_html=True,
                )
                st.markdown(
                    '<div class="dash-card-sub">Gráfico de linha da rentabilidade acumulada em EUR no mês selecionado</div>',
                    unsafe_allow_html=True,
                )

                if df_variacao_carteira is None or df_variacao_carteira.empty:
                    st.info("Sem dados históricos suficientes para calcular a rentabilidade diária.")
                else:
                    meses_disp = sorted(df_variacao_carteira["Mes"].unique().tolist(), reverse=True)
                    col_f_mes, col_res_mes = st.columns([1.15, 2.85])

                    with col_f_mes:
                        mes_sel = st.selectbox("Filtrar por mês", options=meses_disp, key="mes_rentabilidade_carteira")

                    df_mes = df_variacao_carteira[df_variacao_carteira["Mes"] == mes_sel].copy()
                    rent_fim_mes = float(df_mes["Rentabilidade_Pct"].iloc[-1]) if not df_mes.empty else 0.0
                    valor_fim_mes = float(df_mes["Valor_EUR"].iloc[-1]) if not df_mes.empty else 0.0

                    with col_res_mes:
                        st.markdown(
                            f"**Rentabilidade no fecho ({mes_sel}):** `{rent_fim_mes:+.2f}%` &nbsp;•&nbsp; "
                            f"**Valor no fecho:** `{valor_fim_mes:,.2f} €`".replace(",", " ")
                        )

                    dias_lbl = df_mes["Data"].str.slice(5).tolist()
                    vals_rent = df_mes["Rentabilidade_Pct"].tolist()

                    fig_lin, ax_lin = plt.subplots(figsize=(7.6, 3.6), dpi=130)
                    fig_lin.patch.set_alpha(0.0)
                    ax_lin.patch.set_alpha(0.0)

                    ax_lin.plot(
                        dias_lbl,
                        vals_rent,
                        color="#2563EB",
                        linewidth=2.3,
                        marker="o",
                        markersize=3.8,
                        label="Rentabilidade (%)",
                    )
                    ax_lin.axhline(0, color="#64748B", linewidth=1, linestyle="--")

                    arr_rent = np.array(vals_rent, dtype=float)
                    ax_lin.fill_between(
                        dias_lbl,
                        arr_rent,
                        0,
                        where=(arr_rent >= 0),
                        color="#10B981",
                        alpha=0.12,
                        interpolate=True,
                    )
                    ax_lin.fill_between(
                        dias_lbl,
                        arr_rent,
                        0,
                        where=(arr_rent < 0),
                        color="#EF4444",
                        alpha=0.12,
                        interpolate=True,
                    )

                    ax_lin.set_ylabel("Rentabilidade (%)", fontsize=8.5, color="#475569")
                    ax_lin.set_xlabel(f"Dias ({mes_sel})", fontsize=8.5, color="#475569")
                    ax_lin.tick_params(axis="x", rotation=45)
                    ax_lin.grid(axis="y", linestyle="--", alpha=0.35, color="#CBD5E1")
                    ax_lin.set_axisbelow(True)
                    configurar_eixos_limpos(ax_lin)

                    fig_lin.tight_layout()
                    st.pyplot(fig_lin)
                    plt.close(fig_lin)

        with row3_col2:
            with st.container(border=True):
                st.markdown(
                    '<div class="dash-card-title">Rentabilidade por Ano</div>',
                    unsafe_allow_html=True,
                )
                st.markdown(
                    '<div class="dash-card-sub">Resumo no fecho de cada ano (em EUR)</div>',
                    unsafe_allow_html=True,
                )

                if df_rentabilidade_anual is None or df_rentabilidade_anual.empty:
                    st.info("Sem dados anuais calculados.")
                else:
                    st.dataframe(
                        df_rentabilidade_anual,
                        use_container_width=True,
                        hide_index=True,
                        column_config={
                            "Ano": st.column_config.NumberColumn("Ano", format="%d"),
                            "Custo (€)": st.column_config.NumberColumn("Custo", format="%.2f €"),
                            "Valor fecho (€)": st.column_config.NumberColumn("Valor fecho", format="%.2f €"),
                            "Lucro/Prejuízo (€)": st.column_config.NumberColumn("Lucro/Prejuízo", format="%+.2f €"),
                            "Rentabilidade (%)": st.column_config.NumberColumn("Rentab.", format="%+.2f%%"),
                        },
                    )

        st.divider()

        cab_tab1, cab_tab2 = st.columns([3, 1])
        with cab_tab1:
            st.subheader("Detalhe por ativo")
        with cab_tab2:
            mostrar_fechadas = st.toggle("Mostrar posições fechadas (qtd = 0)", value=False)

        df_tabela = df_posicoes if mostrar_fechadas else df_ativas
        df_tabela = df_tabela.sort_values("Valor atual (€)", ascending=False).reset_index(drop=True)

        colunas_ordenadas = [
            "Ativo",
            "Peso (%)",
            "Moeda mercado",
            "Quantidade",
            "Preço médio (€)",
            "Preço atual (€)",
            "Custo total (€)",
            "Valor atual (€)",
            "Lucro/Prejuízo (€)",
            "Rentabilidade (%)",
            "Mais-valias realizadas (€)",
            "Dividendos (€)",
        ]
        colunas_existentes = [c for c in colunas_ordenadas if c in df_tabela.columns]

        st.dataframe(
            df_tabela[colunas_existentes],
            use_container_width=True,
            hide_index=True,
            column_config={
                "Peso (%)": st.column_config.ProgressColumn(
                    "Peso (%)",
                    format="%.1f%%",
                    min_value=0,
                    max_value=100,
                ),
                "Quantidade": st.column_config.NumberColumn("Quantidade", format="%.4f"),
                "Preço médio (€)": st.column_config.NumberColumn("Preço médio", format="%.2f €"),
                "Preço atual (€)": st.column_config.NumberColumn("Preço atual", format="%.2f €"),
                "Custo total (€)": st.column_config.NumberColumn("Custo total", format="%.2f €"),
                "Valor atual (€)": st.column_config.NumberColumn("Valor atual", format="%.2f €"),
                "Lucro/Prejuízo (€)": st.column_config.NumberColumn("Lucro/Prejuízo", format="%+.2f €"),
                "Rentabilidade (%)": st.column_config.NumberColumn("Rentab.", format="%+.2f%%"),
                "Mais-valias realizadas (€)": st.column_config.NumberColumn("MV Realizadas", format="%+.2f €"),
                "Dividendos (€)": st.column_config.NumberColumn("Dividendos", format="%.2f €"),
            },
        )
    else:
        st.info("Ainda não existem posições calculadas.")


# --- Separador 2: Inserir nova transação ---
with tab_nova:
    st.subheader("Registar nova transação")
    with st.form("form_nova_transacao", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        with c1:
            data_mov = st.date_input("Data", value=date.today())
            tipo_mov = st.selectbox("Tipo", ["Compra", "Venda", "Dividendo", "Comissão"])
        with c2:
            ticker_mov = st.text_input("Ticker", placeholder="Ex.: IWDA.AS, EDP.LS, AAPL").strip().upper()
            moeda_mov = st.selectbox("Moeda", ["EUR", "USD"])
        with c3:
            qtd_mov = st.number_input("Quantidade", min_value=0.0, step=0.01, format="%.6f")
            preco_mov = st.number_input("Preco", min_value=0.0, step=0.01, format="%.4f")

        comissao_mov = st.number_input("Comissao", min_value=0.0, step=0.01, format="%.2f")
        guardar = st.form_submit_button("Guardar no Supabase", type="primary")

    if guardar:
        if not ticker_mov:
            st.warning("Preenche o campo Ticker antes de guardar.")
        elif tipo_mov in ["Compra", "Venda"] and (qtd_mov <= 0 or preco_mov < 0):
            st.warning("Para Compra ou Venda, Quantidade deve ser maior que zero e Preco não pode ser negativo.")
        elif tipo_mov == "Dividendo" and qtd_mov * preco_mov <= 0:
            st.warning("Para Dividendo, indica Quantidade e Preco maiores que zero.")
        elif tipo_mov == "Comissão" and comissao_mov <= 0:
            st.warning("Para Comissão, indica um valor de Comissao maior que zero.")
        else:
            try:
                supabase = obter_cliente_supabase()
                inserir_transacao(
                    supabase,
                    {
                        "Data": data_mov,
                        "Ticker": ticker_mov,
                        "Tipo": tipo_mov,
                        "Quantidade": qtd_mov,
                        "Comissao": comissao_mov,
                        "Preco": preco_mov,
                        "Moeda": moeda_mov,
                    },
                )
                st.cache_data.clear()
                st.success("Transação guardada no Supabase!")
                st.rerun()
            except Exception as e:
                st.error(f"Erro ao guardar no Supabase: {e}")


# --- Separador 3: Histórico, edição e eliminação linha a linha ---
with tab_gerir:
    st.subheader("Histórico de transações (edição e eliminação linha a linha)")
    if not transacoes:
        st.info("Não existem transações na tabela.")
    else:
        df_hist = pd.DataFrame(transacoes).sort_values(["Data", "id"], ascending=[False, False]).reset_index(drop=True)

        tickers_disponiveis = sorted(
            {str(t.get("Ticker", "")).strip().upper() for t in transacoes if t.get("Ticker")}
        )
        tipos_disponiveis = sorted(
            {str(t.get("Tipo", "")).strip() for t in transacoes if t.get("Tipo")}
        )
        moedas_disponiveis = sorted(
            {normalizar_moeda(t.get("Moeda")) for t in transacoes}
        )

        f1, f2, f3 = st.columns(3)
        with f1:
            filtro_tickers = st.multiselect(
                "Filtrar por Ticker",
                options=tickers_disponiveis,
                placeholder="Todos os tickers",
            )
        with f2:
            filtro_tipos = st.multiselect(
                "Filtrar por Tipo",
                options=tipos_disponiveis,
                placeholder="Todos os tipos",
            )
        with f3:
            filtro_moedas = st.multiselect(
                "Filtrar por Moeda",
                options=moedas_disponiveis,
                placeholder="Todas as moedas",
            )

        df_filtrado = df_hist.copy()
        if filtro_tickers:
            df_filtrado = df_filtrado[
                df_filtrado["Ticker"].astype(str).str.strip().str.upper().isin(filtro_tickers)
            ]
        if filtro_tipos:
            df_filtrado = df_filtrado[
                df_filtrado["Tipo"].astype(str).str.strip().isin(filtro_tipos)
            ]
        if filtro_moedas:
            df_filtrado = df_filtrado[
                df_filtrado["Moeda"].apply(normalizar_moeda).isin(filtro_moedas)
            ]

        df_filtrado = df_filtrado.reset_index(drop=True)
        df_filtrado["Data"] = pd.to_datetime(df_filtrado["Data"], errors="coerce").dt.date
        df_filtrado["Ticker"] = df_filtrado["Ticker"].astype(str).str.strip().str.upper()
        df_filtrado["Tipo"] = df_filtrado["Tipo"].astype(str).str.strip()
        df_filtrado["Moeda"] = df_filtrado["Moeda"].apply(normalizar_moeda)
        for col_n in ["Quantidade", "Comissao", "Preco"]:
            df_filtrado[col_n] = pd.to_numeric(df_filtrado[col_n], errors="coerce").fillna(0.0)

        df_editor_base = df_filtrado.copy()
        df_editor_base["Apagar"] = False

        cols_editor = ["Apagar", "id", "Data", "Ticker", "Tipo", "Quantidade", "Comissao", "Preco", "Moeda"]
        cols_editor = [c for c in cols_editor if c in df_editor_base.columns]

        st.caption(
            f"A mostrar {len(df_filtrado)} de {len(df_hist)} transações (mais recentes primeiro). "
            "Edita diretamente nas células ou marca 'Apagar' na linha e clica em guardar."
        )

        df_editado = st.data_editor(
            df_editor_base[cols_editor],
            use_container_width=True,
            hide_index=True,
            num_rows="fixed",
            key="editor_transacoes_linha",
            column_config={
                "Apagar": st.column_config.CheckboxColumn("Apagar", default=False),
                "id": st.column_config.NumberColumn("id", disabled=True, format="%d"),
                "Data": st.column_config.DateColumn("Data", format="YYYY-MM-DD", required=True),
                "Ticker": st.column_config.TextColumn("Ticker", required=True),
                "Tipo": st.column_config.SelectboxColumn(
                    "Tipo",
                    options=["Compra", "Venda", "Dividendo", "Comissão"],
                    required=True,
                ),
                "Quantidade": st.column_config.NumberColumn("Quantidade", min_value=0.0, format="%.6f"),
                "Comissao": st.column_config.NumberColumn("Comissao", min_value=0.0, format="%.2f"),
                "Preco": st.column_config.NumberColumn("Preco", min_value=0.0, format="%.4f"),
                "Moeda": st.column_config.SelectboxColumn("Moeda", options=["EUR", "USD"], required=True),
            },
        )

        if st.button("Guardar alterações da tabela", type="primary"):
            try:
                supabase = obter_cliente_supabase()
                originais_por_id = {
                    int(row["id"]): row for _, row in df_filtrado.iterrows() if pd.notna(row.get("id"))
                }

                apagados = 0
                atualizados = 0

                for _, row in df_editado.iterrows():
                    if pd.isna(row.get("id")):
                        continue
                    tid = int(row["id"])
                    orig = originais_por_id.get(tid)
                    if orig is None:
                        continue

                    if bool(row.get("Apagar", False)):
                        eliminar_transacao(supabase, tid)
                        apagados += 1
                        continue

                    novo_ticker = str(row.get("Ticker") or "").strip().upper()
                    if not novo_ticker:
                        st.warning(f"Linha #{tid} ignorada: o campo Ticker não pode ficar vazio.")
                        continue

                    nova_data = pd.to_datetime(row.get("Data")).date() if pd.notna(row.get("Data")) else orig["Data"]
                    novo_tipo = str(row.get("Tipo") or "").strip()
                    nova_moeda = normalizar_moeda(row.get("Moeda"))
                    nova_qtd = float(row.get("Quantidade") or 0.0)
                    nova_com = float(row.get("Comissao") or 0.0)
                    novo_preco = float(row.get("Preco") or 0.0)

                    alterou = (
                        str(nova_data) != str(orig["Data"])
                        or novo_ticker != str(orig["Ticker"]).strip().upper()
                        or novo_tipo != str(orig["Tipo"]).strip()
                        or nova_moeda != normalizar_moeda(orig["Moeda"])
                        or abs(nova_qtd - float(orig["Quantidade"])) > 1e-12
                        or abs(nova_com - float(orig["Comissao"])) > 1e-12
                        or abs(novo_preco - float(orig["Preco"])) > 1e-12
                    )

                    if alterou:
                        atualizar_transacao(
                            supabase,
                            tid,
                            {
                                "Data": nova_data,
                                "Ticker": novo_ticker,
                                "Tipo": novo_tipo,
                                "Quantidade": nova_qtd,
                                "Comissao": nova_com,
                                "Preco": novo_preco,
                                "Moeda": nova_moeda,
                            },
                        )
                        atualizados += 1

                if apagados or atualizados:
                    st.cache_data.clear()
                    st.success(
                        f"Alterações aplicadas no Supabase: {atualizados} atualizada(s) e {apagados} apagada(s)."
                    )
                    st.rerun()
                else:
                    st.info("Não foram detetadas alterações nem linhas marcadas para apagar.")
            except Exception as e:
                st.error(f"Erro ao aplicar alterações: {e}")


# --- Separador 4: Importar transações de Excel ---
with tab_importar:
    st.subheader("Importar transações de ficheiro Excel (.xlsx)")
    st.markdown(
        "Colunas esperadas: **`Data`**, **`Ticker`**, **`Tipo`** (`Compra`, `Venda`, `Dividendo`, `Comissão`), "
        "**`Quantidade`**, **`Comissao`**, **`Preco`**, **`Moeda`** (`EUR` ou `USD`)."
    )

    ficheiro_upload = st.file_uploader(
        "Escolhe o ficheiro Excel",
        type=["xlsx", "xls", "csv"],
    )

    if ficheiro_upload is not None:
        try:
            if ficheiro_upload.name.lower().endswith(".csv"):
                df_imp = pd.read_csv(ficheiro_upload)
            else:
                df_imp = pd.read_excel(ficheiro_upload)

            df_imp.columns = [str(c).strip() for c in df_imp.columns]

            colunas_obrigatorias = ["Data", "Ticker", "Tipo", "Quantidade", "Comissao", "Preco", "Moeda"]
            em_falta = [c for c in colunas_obrigatorias if c not in df_imp.columns]

            if em_falta:
                st.error(f"Faltam estas colunas no ficheiro: {', '.join(em_falta)}")
            else:
                df_limpo = df_imp[colunas_obrigatorias].copy()
                df_limpo["Data"] = pd.to_datetime(df_limpo["Data"], errors="coerce").dt.strftime("%Y-%m-%d")
                df_limpo["Ticker"] = df_limpo["Ticker"].astype(str).str.strip().str.upper()
                df_limpo["Tipo"] = df_limpo["Tipo"].astype(str).str.strip()
                df_limpo["Moeda"] = df_limpo["Moeda"].apply(normalizar_moeda)

                for col_num in ["Quantidade", "Comissao", "Preco"]:
                    if df_limpo[col_num].dtype == object:
                        df_limpo[col_num] = (
                            df_limpo[col_num]
                            .astype(str)
                            .str.replace("€", "", regex=False)
                            .str.replace("$", "", regex=False)
                            .str.replace(" ", "", regex=False)
                            .str.replace(",", ".", regex=False)
                        )
                    df_limpo[col_num] = pd.to_numeric(df_limpo[col_num], errors="coerce").fillna(0.0)

                df_limpo = df_limpo[
                    df_limpo["Data"].notna()
                    & (df_limpo["Ticker"] != "")
                    & (df_limpo["Ticker"] != "NAN")
                ].reset_index(drop=True)

                st.caption(f"Linhas válidas prontas a importar: {len(df_limpo)}")
                st.dataframe(df_limpo, use_container_width=True, hide_index=True)

                if st.button("Importar todas para o Supabase", type="primary"):
                    if df_limpo.empty:
                        st.warning("Não existem linhas válidas para importar.")
                    else:
                        try:
                            supabase = obter_cliente_supabase()
                            registos = df_limpo.to_dict(orient="records")
                            for reg in registos:
                                inserir_transacao(supabase, reg)
                            st.cache_data.clear()
                            st.success(f"{len(registos)} transações importadas com sucesso para o Supabase!")
                            st.rerun()
                        except Exception as e:
                            st.error(f"Erro durante a importação: {e}")

        except Exception as e:
            st.error(f"Não foi possível ler o ficheiro: {e}")