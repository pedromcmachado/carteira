import csv
import yfinance as yf


def obter_taxa_eur_usd() -> float:
    """Devolve quantos USD equivalem a 1 EUR usando o par EURUSD=X."""
    dados = yf.Ticker("EURUSD=X").history(period="5d")
    if dados.empty:
        raise ValueError("Não foi possível obter a taxa de câmbio EUR/USD.")
    return float(dados["Close"].dropna().iloc[-1])


def obter_preco_e_moeda(ticker: str, taxa_eur_usd: float) -> tuple[float, str]:
    """Obtém o último preço de fecho do ticker e converte para EUR se estiver em USD."""
    ativo_yf = yf.Ticker(ticker)

    # Tenta ler a moeda através de fast_info; se não existir, assume EUR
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

    if moeda == "USD":
        preco_eur = preco_original / taxa_eur_usd
    else:
        preco_eur = preco_original

    return preco_eur, moeda


posicoes = {}

with open("transacoes.csv", mode="r", encoding="utf-8") as ficheiro:
    leitor = csv.DictReader(ficheiro)

    for linha in leitor:
        ticker = linha["Ticker"].strip().upper()
        tipo = linha["Tipo"].strip()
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
            custo_operacao = (qtd * preco) + comissao
            posicoes[ticker]["quantidade"] += qtd
            posicoes[ticker]["custo_total"] += custo_operacao

        elif tipo == "Venda":
            if qtd > posicoes[ticker]["quantidade"]:
                print(f"Aviso: venda inválida de {qtd} em {ticker} (sem quantidade suficiente).")
            else:
                preco_medio = posicoes[ticker]["custo_total"] / posicoes[ticker]["quantidade"]
                posicoes[ticker]["quantidade"] -= qtd
                posicoes[ticker]["custo_total"] -= qtd * preco_medio

                if posicoes[ticker]["quantidade"] == 0:
                    posicoes[ticker]["custo_total"] = 0.0

        elif tipo == "Dividendo":
            posicoes[ticker]["dividendos"] += (qtd * preco) - comissao

taxa_eur_usd = obter_taxa_eur_usd()

custo_total_carteira = 0.0
valor_atual_carteira = 0.0
total_dividendos_carteira = 0.0

print(f"Taxa de câmbio atual (EUR/USD): {taxa_eur_usd:.4f}")
print("=== RESUMO DA CARTEIRA ===")

for ticker, dados in posicoes.items():
    qtd_atual = dados["quantidade"]
    custo = dados["custo_total"]
    dividendos = dados["dividendos"]
    preco_medio = (custo / qtd_atual) if qtd_atual > 0 else 0.0

    preco_atual_eur, moeda_original = obter_preco_e_moeda(ticker, taxa_eur_usd)
    valor_posicao_eur = qtd_atual * preco_atual_eur
    mais_valia_latente = valor_posicao_eur - custo
    rentabilidade_pct = (mais_valia_latente / custo * 100) if custo > 0 else 0.0

    custo_total_carteira += custo
    valor_atual_carteira += valor_posicao_eur
    total_dividendos_carteira += dividendos

    print(f"\nAtivo: {ticker} (Moeda origem: {moeda_original})")
    print(f"  Quantidade:      {qtd_atual}")
    print(f"  Preço médio:     {preco_medio:.2f} €")
    print(f"  Preço atual:     {preco_atual_eur:.2f} €")
    print(f"  Custo total:     {custo:.2f} €")
    print(f"  Valor atual:     {valor_posicao_eur:.2f} €")
    print(f"  Lucro/Prejuízo:  {mais_valia_latente:+.2f} € ({rentabilidade_pct:+.2f}%)")
    print(f"  Dividendos:      {dividendos:.2f} €")

lucro_total_carteira = valor_atual_carteira - custo_total_carteira
rentabilidade_total_pct = (lucro_total_carteira / custo_total_carteira * 100) if custo_total_carteira > 0 else 0.0

print("\n================================")
print(f"Custo total da carteira: {custo_total_carteira:.2f} €")
print(f"Valor atual da carteira: {valor_atual_carteira:.2f} €")
print(f"Lucro/Prejuízo total:    {lucro_total_carteira:+.2f} € ({rentabilidade_total_pct:+.2f}%)")
print(f"Total de dividendos:     {total_dividendos_carteira:.2f} €")