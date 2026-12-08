import csv
from datetime import date
import os
from dotenv import load_dotenv
import streamlit as st
from supabase import Client, create_client
import yfinance as yf

load_dotenv()

st.set_page_config(page_title="A Minha Carteira", layout="wide")
st.title("Painel da Carteira de Investimentos")

CAMINHO_CSV = "transacoes.csv"


@st.cache_resource
def obter_cliente_supabase() -> Client:
    url = os.getenv("SUPABASE_URL") or st.secrets.get("SUPABASE_URL")
    key = os.getenv("SUPABASE_KEY") or st.secrets.get("SUPABASE_KEY")
    if not url or not key:
        raise ValueError("Faltam SUPABASE_URL ou SUPABASE_KEY nas variáveis de ambiente / Secrets.")
    return create_client(url, key)


@st.cache_data(ttl=300)
def obter_taxa_eur_usd() -> float:
    dados = yf.Ticker("EURUSD=X").history(period="5d")
    if dados.empty:
        raise ValueError("Não foi possível obter a taxa de câmbio EUR/USD.")
    return float(dados["Close"].dropna().iloc[-1])


@st.cache_data(ttl=300)
def obter_preco_e_moeda(ticker: str, taxa_eur_usd: float) -> tuple[float, str]:
    ativo_yf = yf.Ticker(ticker)
    moeda = "EUR"
    try:
        info_moeda = ativo_yf.fast_info.get("currency")
        if info_moeda:
            moeda = info_moeda.upper()
    except Exception:
        pass

    historico = ativo_yf.history(period="5d")
    if historico.empty:
        raise ValueError(f"Não foi possível obter cotação para {ticker}.")

    preco_original = float(historico["Close"].dropna().iloc[-1])
    preco_eur = preco_original / taxa_eur_usd if moeda == "USD" else preco_original
    return preco_eur, moeda


def importar_csv_se_vazio(supabase: Client, caminho_csv: str = CAMINHO_CSV) -> None:
    """Se a tabela na cloud estiver vazia e existir transacoes.csv, migra os dados."""
    existente = supabase.table("transacoes").select("id").limit(1).execute()
    if existente.data:
        return

    if not os.path.exists(caminho_csv):
        return

    linhas_para_inserir = []
    with open(caminho_csv, mode="r", encoding="utf-8") as ficheiro:
        leitor = csv.DictReader(ficheiro)
        for linha in leitor:
            if not linha.get("Data") or not linha.get("Ticker"):
                continue
            linhas_para_inserir.append({
                "Data": linha["Data"].strip(),
                "Ticker": linha["Ticker"].strip().upper(),
                "Tipo": linha["Tipo"].strip(),
                "Quantidade": float(linha["Quantidade"]),
                "Preco": float(linha["Preco"]),
                "Comissao": float(linha["Comissao"]),
            })

    if linhas_para_inserir:
        supabase.table("transacoes").insert(linhas_para_inserir).execute()


def adicionar_transacao_cloud(
    supabase: Client,
    data_op: date,
    ticker: str,
    tipo: str,
    quantidade: float,
    preco: float,
    comissao: float,
) -> None:
    nova_linha = {
        "Data": data_op.isoformat(),
        "Ticker": ticker.strip().upper(),
        "Tipo": tipo,
        "Quantidade": float(quantidade),
        "Preco": float(preco),
        "Comissao": float(comissao),
    }
    supabase.table("transacoes").insert(nova_linha).execute()


def carregar_posicoes_cloud(supabase: Client) -> dict:
    resposta = supabase.table("transacoes").select("*").order("Data", desc=False).order("id", desc=False).execute()
    linhas = resposta.data or []

    posicoes = {}
    for linha in linhas:
        ticker = str(linha["Ticker"]).strip().upper()
        tipo = str(linha["Tipo"]).strip()
        qtd = float(linha["Quantidade"])
        preco = float(linha["Preco"])
        comissao = float(linha["Comissao"])

        if ticker not in posicoes:
            posicoes[ticker] = {
                "quantidade": 0.0,
                "custo_total": 0.0,
                "dividendos": 0.0,
            }

        if tipo == "Compra":
            posicoes[ticker]["quantidade"] += qtd
            posicoes[ticker]["custo_total"] += (qtd * preco) + comissao

        elif tipo == "Venda":
            if qtd <= posicoes[ticker]["quantidade"] and posicoes[ticker]["quantidade"] > 0:
                preco_medio = posicoes[ticker]["custo_total"] / posicoes[ticker]["quantidade"]
                posicoes[ticker]["quantidade"] -= qtd
                posicoes[ticker]["custo_total"] -= qtd * preco_medio
                if posicoes[ticker]["quantidade"] == 0:
                    posicoes[ticker]["custo_total"] = 0.0

        elif tipo == "Dividendo":
            posicoes[ticker]["dividendos"] += (qtd * preco) - comissao

    return posicoes


# --- Corpo principal ---
try:
    supabase = obter_cliente_supabase()
    importar_csv_se_vazio(supabase, CAMINHO_CSV)

    # Barra lateral: Nova transação na cloud
    with st.sidebar:
        st.header("Nova Transação (Cloud)")
        with st.form("form_transacao", clear_on_submit=True):
            data_op = st.date_input("Data", value=date.today())
            ticker_input = st.text_input("Ticker", placeholder="Ex: VWCE.DE ou AAPL")
            tipo_op = st.selectbox("Tipo", ["Compra", "Venda", "Dividendo"])
            qtd_input = st.number_input("Quantidade", min_value=0.0001, value=1.0, step=1.0, format="%.4f")
            preco_input = st.number_input("Preço (€)", min_value=0.0, value=100.0, step=0.01, format="%.2f")
            comissao_input = st.number_input("Comissão (€)", min_value=0.0, value=0.0, step=0.01, format="%.2f")

            submeter = st.form_submit_button("Guardar na cloud", use_container_width=True)

            if submeter:
                if not ticker_input.strip():
                    st.warning("Indica um Ticker antes de guardar.")
                else:
                    adicionar_transacao_cloud(
                        supabase=supabase,
                        data_op=data_op,
                        ticker=ticker_input,
                        tipo=tipo_op,
                        quantidade=qtd_input,
                        preco=preco_input,
                        comissao=comissao_input,
                    )
                    st.success("Transação guardada no Supabase!")
                    st.rerun()

    taxa_eur_usd = obter_taxa_eur_usd()
    posicoes = carregar_posicoes_cloud(supabase)

    custo_total_carteira = 0.0
    valor_atual_carteira = 0.0
    total_dividendos_carteira = 0.0
    linhas_tabela = []

    for ticker, dados in posicoes.items():
        qtd_atual = dados["quantidade"]
        custo = dados["custo_total"]
        dividendos = dados["dividendos"]
        preco_medio = (custo / qtd_atual) if qtd_atual > 0 else 0.0

        preco_atual_eur, moeda_origem = obter_preco_e_moeda(ticker, taxa_eur_usd)
        valor_posicao_eur = qtd_atual * preco_atual_eur
        mais_valia = valor_posicao_eur - custo
        rentabilidade_pct = (mais_valia / custo * 100) if custo > 0 else 0.0

        custo_total_carteira += custo
        valor_atual_carteira += valor_posicao_eur
        total_dividendos_carteira += dividendos

        linhas_tabela.append({
            "Ativo": ticker,
            "Moeda": moeda_origem,
            "Quantidade": qtd_atual,
            "Preço Médio (€)": round(preco_medio, 2),
            "Preço Atual (€)": round(preco_atual_eur, 2),
            "Custo Total (€)": round(custo, 2),
            "Valor Atual (€)": round(valor_posicao_eur, 2),
            "Lucro/Prejuízo (€)": round(mais_valia, 2),
            "Rentabilidade (%)": round(rentabilidade_pct, 2),
            "Dividendos (€)": round(dividendos, 2),
        })

    lucro_total = valor_atual_carteira - custo_total_carteira
    rentabilidade_total = (lucro_total / custo_total_carteira * 100) if custo_total_carteira > 0 else 0.0

    st.caption(f"Dados alojados no Supabase | Taxa EUR/USD: {taxa_eur_usd:.4f} (cache de 5 min)")

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Valor Atual", f"{valor_atual_carteira:,.2f} €")
    col2.metric("Total Investido", f"{custo_total_carteira:,.2f} €")
    col3.metric("Lucro / Prejuízo", f"{lucro_total:+,.2f} €", f"{rentabilidade_total:+.2f}%")
    col4.metric("Dividendos", f"{total_dividendos_carteira:,.2f} €")

    st.subheader("Posições da Carteira")
    st.dataframe(linhas_tabela, use_container_width=True, hide_index=True)

except Exception as erro:
    st.error(f"Ocorreu um problema ao carregar os dados: {erro}")