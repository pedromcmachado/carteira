from datetime import date
import hmac
import traceback
import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from motor_carteira import (
    atualizar_transacao,
    calcular_carteira,
    eliminar_transacao,
    inserir_transacao,
    ler_transacoes,
    normalizar_moeda,
    obter_cliente_supabase,
    obter_password_app,
)


st.set_page_config(page_title="Painel da Carteira de Investimentos", layout="wide")
st.title("Painel da Carteira de Investimentos")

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

    with st.sidebar:
        if st.button("Terminar sessão"):
            st.session_state["autenticado"] = False
            st.rerun()


@st.cache_data(ttl=120)
def carregar_dados_carteira():
    supabase = obter_cliente_supabase()
    transacoes = ler_transacoes(supabase)
    resumo = calcular_carteira(transacoes)
    return transacoes, resumo


try:
    transacoes, resumo = carregar_dados_carteira()
except Exception as e:
    st.error(f"Ocorreu um problema ao carregar os dados: {e}")
    st.code(traceback.format_exc())
    st.stop()


for aviso in resumo.get("avisos", []):
    st.warning(aviso)


# --- Métricas globais ---
col_m1, col_m2, col_m3, col_m4, col_m5, col_m6 = st.columns(6)
col_m1.metric("Valor atual", f"{resumo['valor_atual']:.2f} €")
col_m2.metric("Custo total", f"{resumo['custo_total']:.2f} €")
col_m3.metric(
    "Lucro / Prejuízo",
    f"{resumo['lucro_total']:+.2f} €",
    f"{resumo['rentabilidade_pct']:+.2f}%",
)
col_m4.metric("Mais-valias realizadas", f"{resumo.get('mais_valias_realizadas', 0.0):+.2f} €")
col_m5.metric("Dividendos", f"{resumo['total_dividendos']:.2f} €")
col_m6.metric("Taxa EUR/USD", f"{resumo['taxa_eur_usd']:.4f}")


tab_resumo, tab_nova, tab_gerir, tab_importar = st.tabs(
    ["Posições", "Nova transação", "Editar / Apagar transações", "Importar Excel"]
)


# --- Separador 1: Posições atuais ---
with tab_resumo:
    st.subheader("Posições da carteira")
    if resumo["posicoes"]:
        df_posicoes = pd.DataFrame(resumo["posicoes"])
        st.dataframe(df_posicoes, use_container_width=True, hide_index=True)

        # Filtra posições com quantidade > 0 para os gráficos
        df_ativas = df_posicoes[df_posicoes["Quantidade"] > 0].copy()

        if not df_ativas.empty:
            st.divider()
            ativos = df_ativas["Ativo"].tolist()
            valores_atuais = df_ativas["Valor atual (€)"].tolist()
            custos_totais = df_ativas["Custo total (€)"].tolist()
            lucros = df_ativas["Lucro/Prejuízo (€)"].tolist()

            g1, g2 = st.columns(2)

            # Gráfico 1 (estático): Valor atual por ativo
            with g1:
                st.markdown("**Valor atual por ativo (€)**")
                fig1, ax1 = plt.subplots(figsize=(6, 3.6))
                ax1.bar(ativos, valores_atuais, color="#2563EB")
                ax1.set_ylabel("€")
                ax1.tick_params(axis="x", rotation=25)
                ax1.grid(axis="y", linestyle="--", alpha=0.4)
                ax1.spines["top"].set_visible(False)
                ax1.spines["right"].set_visible(False)
                fig1.tight_layout()
                st.pyplot(fig1)
                plt.close(fig1)

            # Gráfico 2 (estático): Custo total vs. Valor atual
            with g2:
                st.markdown("**Custo total vs. Valor atual (€)**")
                x = range(len(ativos))
                largura = 0.38

                fig2, ax2 = plt.subplots(figsize=(6, 3.6))
                ax2.bar([i - largura / 2 for i in x], custos_totais, width=largura, label="Custo total", color="#64748B")
                ax2.bar([i + largura / 2 for i in x], valores_atuais, width=largura, label="Valor atual", color="#16A34A")
                ax2.set_xticks(list(x))
                ax2.set_xticklabels(ativos, rotation=25)
                ax2.set_ylabel("€")
                ax2.legend()
                ax2.grid(axis="y", linestyle="--", alpha=0.4)
                ax2.spines["top"].set_visible(False)
                ax2.spines["right"].set_visible(False)
                fig2.tight_layout()
                st.pyplot(fig2)
                plt.close(fig2)

            # Gráfico 3 (estático): Lucro / Prejuízo por ativo
            st.markdown("**Lucro / Prejuízo por ativo (€)**")
            cores_lp = ["#16A34A" if v >= 0 else "#DC2626" for v in lucros]

            fig3, ax3 = plt.subplots(figsize=(10, 3.4))
            ax3.bar(ativos, lucros, color=cores_lp)
            ax3.axhline(0, color="#334155", linewidth=1)
            ax3.set_ylabel("€")
            ax3.tick_params(axis="x", rotation=25)
            ax3.grid(axis="y", linestyle="--", alpha=0.4)
            ax3.spines["top"].set_visible(False)
            ax3.spines["right"].set_visible(False)
            fig3.tight_layout()
            st.pyplot(fig3)
            plt.close(fig3)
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
            ticker_mov = st.text_input("Ticker", placeholder="Ex.: VWCE.DE, EDP.LS, AAPL").strip().upper()
            moeda_mov = st.selectbox("Moeda", ["EUR", "USD"])
        with c3:
            qtd_mov = st.number_input("Quantidade", min_value=0.0, step=0.01, format="%.6f")
            preco_mov = st.number_input("Preco", min_value=0.0, step=0.01, format="%.4f")

        comissao_mov = st.number_input("Comissao", min_value=0.0, step=0.01, format="%.2f")
        guardar = st.form_submit_button("Guardar no Supabase")

    if guardar:
        if not ticker_mov:
            st.warning("Preenche o campo Ticker antes de guardar.")
        elif tipo_mov in ["Compra", "Venda"] and (qtd_mov <= 0 or preco_mov <= 0):
            st.warning("Para Compra ou Venda, Quantidade e Preco devem ser maiores que zero.")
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


# --- Separador 3: Histórico, editar e apagar ---
with tab_gerir:
    st.subheader("Histórico de transações")
    if not transacoes:
        st.info("Não existem transações na tabela.")
    else:
        df_hist = pd.DataFrame(transacoes)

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

        st.caption(f"A mostrar {len(df_filtrado)} de {len(df_hist)} transações.")
        st.dataframe(df_filtrado, use_container_width=True, hide_index=True)

        st.divider()
        st.subheader("Editar ou apagar uma transação")

        usar_apenas_filtradas = st.checkbox(
            "Limitar seleção de ID às transações filtradas",
            value=True,
        )

        origem_edicao = (
            df_filtrado.to_dict(orient="records") if usar_apenas_filtradas else transacoes
        )
        opcoes_ids = [t["id"] for t in origem_edicao if "id" in t]
        mapa_transacoes = {t["id"]: t for t in transacoes if "id" in t}

        if not opcoes_ids:
            st.info("Nenhuma transação corresponde aos filtros atuais para editar ou apagar.")
        else:
            id_escolhido = st.selectbox(
                "Seleciona o ID da transação",
                options=opcoes_ids,
                format_func=lambda tid: (
                    f"#{tid} | {mapa_transacoes[tid].get('Data')} | "
                    f"{mapa_transacoes[tid].get('Ticker')} | {mapa_transacoes[tid].get('Tipo')} | "
                    f"{normalizar_moeda(mapa_transacoes[tid].get('Moeda'))}"
                ),
            )

            atual = mapa_transacoes[id_escolhido]
            data_atual = pd.to_datetime(atual["Data"]).date() if atual.get("Data") else date.today()
            tipos_opcoes = ["Compra", "Venda", "Dividendo", "Comissão"]
            idx_tipo = tipos_opcoes.index(atual["Tipo"]) if atual.get("Tipo") in tipos_opcoes else 0
            moedas_opcoes = ["EUR", "USD"]
            moeda_atual = normalizar_moeda(atual.get("Moeda"))
            idx_moeda = moedas_opcoes.index(moeda_atual)

            with st.form("form_editar_transacao"):
                e1, e2, e3 = st.columns(3)
                with e1:
                    edit_data = st.date_input("Data", value=data_atual, key="edit_data")
                    edit_tipo = st.selectbox("Tipo", tipos_opcoes, index=idx_tipo, key="edit_tipo")
                with e2:
                    edit_ticker = st.text_input(
                        "Ticker", value=str(atual.get("Ticker", "")), key="edit_ticker"
                    ).strip().upper()
                    edit_moeda = st.selectbox("Moeda", moedas_opcoes, index=idx_moeda, key="edit_moeda")
                with e3:
                    edit_qtd = st.number_input(
                        "Quantidade",
                        min_value=0.0,
                        value=float(atual.get("Quantidade") or 0.0),
                        step=0.01,
                        format="%.6f",
                        key="edit_qtd",
                    )
                    edit_preco = st.number_input(
                        "Preco",
                        min_value=0.0,
                        value=float(atual.get("Preco") or 0.0),
                        step=0.01,
                        format="%.4f",
                        key="edit_preco",
                    )

                edit_comissao = st.number_input(
                    "Comissao",
                    min_value=0.0,
                    value=float(atual.get("Comissao") or 0.0),
                    step=0.01,
                    format="%.2f",
                    key="edit_comissao",
                )

                b_col1, b_col2 = st.columns(2)
                atualizar_btn = b_col1.form_submit_button("Guardar alterações")
                apagar_btn = b_col2.form_submit_button("Apagar transação")

            if atualizar_btn:
                if not edit_ticker:
                    st.warning("O campo Ticker não pode ficar vazio.")
                else:
                    try:
                        supabase = obter_cliente_supabase()
                        atualizar_transacao(
                            supabase,
                            id_escolhido,
                            {
                                "Data": edit_data,
                                "Ticker": edit_ticker,
                                "Tipo": edit_tipo,
                                "Quantidade": edit_qtd,
                                "Comissao": edit_comissao,
                                "Preco": edit_preco,
                                "Moeda": edit_moeda,
                            },
                        )
                        st.cache_data.clear()
                        st.success(f"Transação #{id_escolhido} atualizada!")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Erro ao atualizar transação: {e}")

            if apagar_btn:
                try:
                    supabase = obter_cliente_supabase()
                    eliminar_transacao(supabase, id_escolhido)
                    st.cache_data.clear()
                    st.success(f"Transação #{id_escolhido} apagada!")
                    st.rerun()
                except Exception as e:
                    st.error(f"Erro ao apagar transação: {e}")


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