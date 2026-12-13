import os
from dotenv import load_dotenv
from supabase import create_client, Client
import streamlit as st
import yfinance as yf


load_dotenv()

TABELA_TRANSACOES = "transacoes"


def obter_segredo(nome: str) -> str | None:
    """Lê uma variável primeiro de st.secrets (nuvem) e depois do ambiente / .env (local)."""
    try:
        if nome in st.secrets:
            return str(st.secrets[nome])
    except Exception:
        pass
    return os.getenv(nome)


def obter_password_app() -> str | None:
    """Devolve a palavra-passe configurada em st.secrets ou no ambiente / .env."""
    senha = obter_segredo("APP_PASSWORD")
    return senha.strip() if senha else None


def obter_cliente_supabase() -> Client:
    """Cria e devolve o cliente ligado ao Supabase."""
    url = obter_segredo("SUPABASE_URL")
    key = obter_segredo("SUPABASE_KEY")
    if not url or not key:
        raise ValueError("Faltam SUPABASE_URL ou SUPABASE_KEY nos Secrets ou no ficheiro .env.")
    return create_client(url, key)


def normalizar_moeda(moeda: str | None) -> str:
    """Normaliza a moeda para 'EUR' ou 'USD'."""
    m = str(moeda or "EUR").strip().upper()
    if m in {"USD", "US$", "DOLAR", "DÓLAR"}:
        return "USD"
    return "EUR"


def ler_transacoes(supabase: Client, tabela: str = TABELA_TRANSACOES) -> list[dict]:
    """Lê todas as transações guardadas no Supabase, ordenadas por Data e id."""
    resposta = (
        supabase.table(tabela)
        .select("id, Data, Ticker, Tipo, Quantidade, Comissao, Preco, Moeda")
        .order("Data", desc=False)
        .order("id", desc=False)
        .execute()
    )
    return resposta.data or []


def inserir_transacao(supabase: Client, dados: dict, tabela: str = TABELA_TRANSACOES) -> dict:
    """Insere uma nova transação na tabela do Supabase."""
    payload = {
        "Data": str(dados["Data"]),
        "Ticker": str(dados["Ticker"]).strip().upper(),
        "Tipo": str(dados["Tipo"]).strip(),
        "Quantidade": float(dados.get("Quantidade") or 0.0),
        "Comissao": float(dados.get("Comissao") or 0.0),
        "Preco": float(dados.get("Preco") or 0.0),
        "Moeda": normalizar_moeda(dados.get("Moeda")),
    }
    resposta = supabase.table(tabela).insert(payload).execute()
    return resposta.data[0] if resposta.data else {}


def atualizar_transacao(
    supabase: Client, transacao_id: int, dados: dict, tabela: str = TABELA_TRANSACOES
) -> dict:
    """Atualiza uma transação existente no Supabase pelo seu id."""
    payload = {
        "Data": str(dados["Data"]),
        "Ticker": str(dados["Ticker"]).strip().upper(),
        "Tipo": str(dados["Tipo"]).strip(),
        "Quantidade": float(dados.get("Quantidade") or 0.0),
        "Comissao": float(dados.get("Comissao") or 0.0),
        "Preco": float(dados.get("Preco") or 0.0),
        "Moeda": normalizar_moeda(dados.get("Moeda")),
    }
    resposta = supabase.table(tabela).update(payload).eq("id", int(transacao_id)).execute()
    return resposta.data[0] if resposta.data else {}


def eliminar_transacao(supabase: Client, transacao_id: int, tabela: str = TABELA_TRANSACOES) -> None:
    """Apaga uma transação do Supabase pelo seu id."""
    supabase.table(tabela).delete().eq("id", int(transacao_id)).execute()


def obter_taxa_eur_usd() -> float:
    """Devolve quantos USD equivalem a 1 EUR usando o par EURUSD=X."""
    dados = yf.Ticker("EURUSD=X").history(period="5d")
    if dados is None or dados.empty or "Close" not in dados:
        raise ValueError("Não foi possível obter a taxa de câmbio EUR/USD.")
    fechos = dados["Close"].dropna()
    if fechos.empty:
        raise ValueError("Sem cotações válidas para a taxa EUR/USD.")
    return float(fechos.iloc[-1])


def para_eur(valor: float, moeda: str, taxa_eur_usd: float) -> float:
    """Converte um valor em EUR ou USD para EUR."""
    return (valor / taxa_eur_usd) if normalizar_moeda(moeda) == "USD" else valor


def obter_preco_e_moeda(ticker: str, taxa_eur_usd: float) -> tuple[float, str]:
    """Obtém o último preço de fecho do ticker e converte para EUR se estiver em USD."""
    ativo_yf = yf.Ticker(ticker)

    moeda = "EUR"
    try:
        fast_info = getattr(ativo_yf, "fast_info", None)
        if fast_info is not None:
            info_moeda = None
            if isinstance(fast_info, dict):
                info_moeda = fast_info.get("currency")
            else:
                try:
                    info_moeda = fast_info["currency"]
                except Exception:
                    info_moeda = getattr(fast_info, "currency", None)
            if info_moeda:
                moeda = str(info_moeda).upper()
    except Exception:
        pass

    historico = ativo_yf.history(period="5d")
    if historico is None or historico.empty or "Close" not in historico:
        raise ValueError(f"Não foi possível obter cotação para {ticker}.")

    fechos = historico["Close"].dropna()
    if fechos.empty:
        raise ValueError(f"Sem preços de fecho válidos para {ticker}.")

    preco_original = float(fechos.iloc[-1])
    preco_eur = (preco_original / taxa_eur_usd) if moeda == "USD" else preco_original
    return preco_eur, moeda


def calcular_carteira(transacoes: list[dict]) -> dict:
    """Calcula posições, mais-valias latentes/realizadas e totais da carteira (em EUR)."""
    taxa_eur_usd = obter_taxa_eur_usd()
    posicoes: dict[str, dict] = {}
    avisos: list[str] = []

    for linha in transacoes:
        ticker = str(linha.get("Ticker", "")).strip().upper()
        tipo = str(linha.get("Tipo", "")).strip()
        if not ticker or not tipo:
            continue

        moeda_tx = normalizar_moeda(linha.get("Moeda"))
        qtd = float(linha.get("Quantidade") or 0.0)
        preco_eur_tx = para_eur(float(linha.get("Preco") or 0.0), moeda_tx, taxa_eur_usd)
        comissao_eur_tx = para_eur(float(linha.get("Comissao") or 0.0), moeda_tx, taxa_eur_usd)

        if ticker not in posicoes:
            posicoes[ticker] = {
                "quantidade": 0.0,
                "custo_total": 0.0,
                "dividendos": 0.0,
                "mais_valias_realizadas": 0.0,
                "moedas_tx": set(),
            }

        posicoes[ticker]["moedas_tx"].add(moeda_tx)

        if tipo == "Compra":
            custo_operacao = (qtd * preco_eur_tx) + comissao_eur_tx
            posicoes[ticker]["quantidade"] += qtd
            posicoes[ticker]["custo_total"] += custo_operacao

        elif tipo == "Venda":
            if qtd > posicoes[ticker]["quantidade"]:
                avisos.append(f"Venda inválida de {qtd} em {ticker} (quantidade insuficiente).")
            else:
                preco_medio = (
                    posicoes[ticker]["custo_total"] / posicoes[ticker]["quantidade"]
                    if posicoes[ticker]["quantidade"] > 0
                    else 0.0
                )
                custo_vendido = qtd * preco_medio
                receita_liquida = (qtd * preco_eur_tx) - comissao_eur_tx
                mais_valia_venda = receita_liquida - custo_vendido

                posicoes[ticker]["mais_valias_realizadas"] += mais_valia_venda
                posicoes[ticker]["quantidade"] -= qtd
                posicoes[ticker]["custo_total"] -= custo_vendido

                if posicoes[ticker]["quantidade"] <= 1e-12:
                    posicoes[ticker]["quantidade"] = 0.0
                    posicoes[ticker]["custo_total"] = 0.0

        elif tipo == "Dividendo":
            posicoes[ticker]["dividendos"] += (qtd * preco_eur_tx) - comissao_eur_tx

        elif tipo == "Comissão":
            posicoes[ticker]["custo_total"] += comissao_eur_tx

    custo_total_carteira = 0.0
    valor_atual_carteira = 0.0
    total_dividendos_carteira = 0.0
    total_mais_valias_realizadas = 0.0
    linhas_resumo = []

    for ticker, dados in posicoes.items():
        qtd_atual = dados["quantidade"]
        custo = dados["custo_total"]
        dividendos = dados["dividendos"]
        mv_realizadas = dados["mais_valias_realizadas"]
        preco_medio = (custo / qtd_atual) if qtd_atual > 0 else 0.0

        try:
            preco_atual_eur, moeda_mercado = obter_preco_e_moeda(ticker, taxa_eur_usd)
        except Exception as erro_cotacao:
            avisos.append(f"Sem cotação atual para {ticker} ({erro_cotacao}). Valor atual assumido como 0,00 €.")
            preco_atual_eur, moeda_mercado = 0.0, "N/D"

        valor_posicao_eur = qtd_atual * preco_atual_eur
        mais_valia_latente = valor_posicao_eur - custo
        rentabilidade_pct = (mais_valia_latente / custo * 100) if custo > 0 else 0.0

        custo_total_carteira += custo
        valor_atual_carteira += valor_posicao_eur
        total_dividendos_carteira += dividendos
        total_mais_valias_realizadas += mv_realizadas

        linhas_resumo.append(
            {
                "Ativo": ticker,
                "Moeda registo": ", ".join(sorted(dados["moedas_tx"])),
                "Moeda mercado": moeda_mercado,
                "Quantidade": qtd_atual,
                "Preço médio (€)": round(preco_medio, 2),
                "Preço atual (€)": round(preco_atual_eur, 2),
                "Custo total (€)": round(custo, 2),
                "Valor atual (€)": round(valor_posicao_eur, 2),
                "Lucro/Prejuízo (€)": round(mais_valia_latente, 2),
                "Mais-valias realizadas (€)": round(mv_realizadas, 2),
                "Rentabilidade (%)": round(rentabilidade_pct, 2),
                "Dividendos (€)": round(dividendos, 2),
            }
        )

    lucro_total_carteira = valor_atual_carteira - custo_total_carteira
    rentabilidade_total_pct = (
        (lucro_total_carteira / custo_total_carteira * 100) if custo_total_carteira > 0 else 0.0
    )

    return {
        "taxa_eur_usd": taxa_eur_usd,
        "custo_total": custo_total_carteira,
        "valor_atual": valor_atual_carteira,
        "lucro_total": lucro_total_carteira,
        "mais_valias_realizadas": total_mais_valias_realizadas,
        "rentabilidade_pct": rentabilidade_total_pct,
        "total_dividendos": total_dividendos_carteira,
        "posicoes": linhas_resumo,
        "avisos": avisos,
    }