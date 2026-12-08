tickers = ["VWCE.DE", "EDP.LS", "IWDA.AS"]
quantidades = [10, 200, 15]
precos_atuais = [122.00, 3.65, 92.50]

valor_total_carteira = 0

for i in range(len(tickers)):
    ticker = tickers[i]
    qtd = quantidades[i]
    preco = precos_atuais[i]

    valor_posicao = qtd * preco
    valor_total_carteira = valor_total_carteira + valor_posicao

    print(ticker, "-> Valor:", round(valor_posicao, 2), "€")

print("--------------------------------")
print("Valor total da carteira:", round(valor_total_carteira, 2), "€")