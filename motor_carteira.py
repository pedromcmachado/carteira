import os
from dotenv import load_dotenv
import numpy as np
import pandas as pd
from supabase import Client, create_client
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
            avisos.append(
                f"Sem cotação atual para {ticker} ({erro_cotacao}). Valor atual assumido como 0,00 €."
            )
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


def calcular_variacao_diaria_carteira(transacoes: list[dict]) -> pd.DataFrame:
    """
    Reconstrói a série diária (em EUR) da posição total da carteira e da rentabilidade acumulada
    a partir das transações e do histórico diário de preços no yfinance.
    Devolve colunas: Data, Mes, Ano, Valor_EUR, Custo_EUR, Lucro_EUR, Rentabilidade_Pct, Variacao_EUR, Variacao_Pct.
    """
    colunas_vazias = [
        "Data",
        "Mes",
        "Ano",
        "Valor_EUR",
        "Custo_EUR",
        "Lucro_EUR",
        "Rentabilidade_Pct",
        "Variacao_EUR",
        "Variacao_Pct",
    ]
    if not transacoes:
        return pd.DataFrame(columns=colunas_vazias)

    df_tx = pd.DataFrame(transacoes).copy()
    df_tx["Data_dt"] = pd.to_datetime(df_tx["Data"], errors="coerce")
    df_tx["Ticker"] = df_tx["Ticker"].astype(str).str.strip().str.upper()
    df_tx["Tipo"] = df_tx["Tipo"].astype(str).str.strip()
    df_tx["Moeda"] = df_tx["Moeda"].apply(normalizar_moeda)
    for col in ["Quantidade", "Preco", "Comissao"]:
        df_tx[col] = pd.to_numeric(df_tx[col], errors="coerce").fillna(0.0)

    df_tx = df_tx.dropna(subset=["Data_dt"]).sort_values(["Data_dt", "id"])
    if df_tx.empty:
        return pd.DataFrame(columns=colunas_vazias)

    data_inicio = df_tx["Data_dt"].min().strftime("%Y-%m-%d")
    hoje = pd.Timestamp.today().normalize()
    data_fim = (hoje + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    calendario = pd.date_range(start=data_inicio, end=hoje, freq="D")

    # Histórico diário EUR/USD
    fx_hist = yf.Ticker("EURUSD=X").history(start=data_inicio, end=data_fim)
    serie_fx = pd.Series(1.0, index=calendario, dtype=float)
    if fx_hist is not None and not fx_hist.empty and "Close" in fx_hist:
        fx_close = fx_hist["Close"].dropna()
        if not fx_close.empty:
            fx_close.index = pd.to_datetime(fx_close.index).tz_localize(None).normalize()
            fx_close = fx_close[~fx_close.index.duplicated(keep="last")]
            serie_fx = fx_close.reindex(calendario).ffill().bfill().fillna(1.0)

    tickers_unicos = sorted(df_tx["Ticker"].unique().tolist())
    valores_por_ticker: dict[str, pd.Series] = {}
    custos_por_ticker: dict[str, pd.Series] = {}

    for tkr in tickers_unicos:
        qtd_diaria = pd.Series(0.0, index=calendario, dtype=float)
        custo_diario = pd.Series(0.0, index=calendario, dtype=float)
        qtd_acc = 0.0
        custo_acc = 0.0

        tx_tkr = df_tx[df_tx["Ticker"] == tkr].sort_values(["Data_dt", "id"])
        for _, r in tx_tkr.iterrows():
            dia_r = r["Data_dt"].normalize()
            if dia_r not in calendario:
                continue
            fx_dia = float(serie_fx.loc[dia_r]) if serie_fx.loc[dia_r] > 0 else 1.0
            moeda_tx = r["Moeda"]
            qtd_tx = float(r["Quantidade"])
            preco_eur_tx = para_eur(float(r["Preco"]), moeda_tx, fx_dia)
            com_eur_tx = para_eur(float(r["Comissao"]), moeda_tx, fx_dia)
            tipo_tx = r["Tipo"]

            if tipo_tx == "Compra":
                qtd_acc += qtd_tx
                custo_acc += (qtd_tx * preco_eur_tx) + com_eur_tx
            elif tipo_tx == "Venda":
                if qtd_acc > 0:
                    preco_med = custo_acc / qtd_acc
                    qtd_vendida = min(qtd_tx, qtd_acc)
                    custo_acc -= qtd_vendida * preco_med
                    qtd_acc -= qtd_vendida
                    if qtd_acc <= 1e-12:
                        qtd_acc = 0.0
                        custo_acc = 0.0
            elif tipo_tx == "Comissão":
                custo_acc += com_eur_tx

            qtd_diaria.loc[dia_r:] = qtd_acc
            custo_diario.loc[dia_r:] = custo_acc

        custos_por_ticker[tkr] = custo_diario

        hist_t = yf.Ticker(tkr).history(start=data_inicio, end=data_fim)
        if hist_t is None or hist_t.empty or "Close" not in hist_t:
            continue

        fechos_t = hist_t["Close"].dropna()
        if fechos_t.empty:
            continue

        fechos_t.index = pd.to_datetime(fechos_t.index).tz_localize(None).normalize()
        fechos_t = fechos_t[~fechos_t.index.duplicated(keep="last")]
        preco_serie = fechos_t.reindex(calendario).ffill()

        moeda_t = "EUR"
        try:
            fi = getattr(yf.Ticker(tkr), "fast_info", None)
            if fi is not None:
                c_moeda = fi.get("currency") if isinstance(fi, dict) else getattr(fi, "currency", None)
                if c_moeda:
                    moeda_t = str(c_moeda).upper()
        except Exception:
            pass

        preco_eur = (preco_serie / serie_fx) if moeda_t == "USD" else preco_serie
        valores_por_ticker[tkr] = (qtd_diaria * preco_eur).fillna(0.0)

    if not valores_por_ticker:
        return pd.DataFrame(columns=colunas_vazias)

    valor_total_diario = pd.DataFrame(valores_por_ticker).sum(axis=1)
    custo_total_diario = pd.DataFrame(custos_por_ticker).sum(axis=1)

    df_res = pd.DataFrame(
        {
            "Data_dt": calendario,
            "Valor_EUR": valor_total_diario.values,
            "Custo_EUR": custo_total_diario.values,
        }
    )
    df_res["Lucro_EUR"] = df_res["Valor_EUR"] - df_res["Custo_EUR"]
    df_res["Rentabilidade_Pct"] = np.where(
        df_res["Custo_EUR"] > 0,
        (df_res["Lucro_EUR"] / df_res["Custo_EUR"]) * 100.0,
        0.0,
    )
    df_res["Variacao_EUR"] = df_res["Valor_EUR"].diff().fillna(0.0)
    prev_val = df_res["Valor_EUR"].shift(1)
    df_res["Variacao_Pct"] = np.where(
        (prev_val.notna()) & (prev_val > 0),
        (df_res["Variacao_EUR"] / prev_val) * 100.0,
        0.0,
    )
    df_res["Data"] = df_res["Data_dt"].dt.strftime("%Y-%m-%d")
    df_res["Mes"] = df_res["Data_dt"].dt.strftime("%Y-%m")
    df_res["Ano"] = df_res["Data_dt"].dt.year
    return df_res[colunas_vazias]


def calcular_rentabilidade_anual(df_variacao: pd.DataFrame) -> pd.DataFrame:
    """Agrupa a série diária por ano para mostrar o resumo anual da rentabilidade da carteira."""
    colunas = ["Ano", "Custo (€)", "Valor fecho (€)", "Lucro/Prejuízo (€)", "Rentabilidade (%)"]
    if df_variacao is None or df_variacao.empty:
        return pd.DataFrame(columns=colunas)

    linhas = []
    for ano, grupo in df_variacao.groupby("Ano", sort=True):
        ultimo = grupo.iloc[-1]
        custo_ano = float(ultimo["Custo_EUR"])
        valor_ano = float(ultimo["Valor_EUR"])
        lucro_ano = float(ultimo["Lucro_EUR"])
        rent_ano = float(ultimo["Rentabilidade_Pct"])
        linhas.append(
            {
                "Ano": int(ano),
                "Custo (€)": round(custo_ano, 2),
                "Valor fecho (€)": round(valor_ano, 2),
                "Lucro/Prejuízo (€)": round(lucro_ano, 2),
                "Rentabilidade (%)": round(rent_ano, 2),
            }
        )

    return pd.DataFrame(linhas).sort_values("Ano", ascending=False).reset_index(drop=True)