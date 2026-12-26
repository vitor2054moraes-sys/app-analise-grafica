# Análise Gráfica

**A market analysis web app: capital flow, risk and chart patterns, with honest statistics.**
US stocks and ETFs, Brazil's B3, crypto and FX. Python (FastAPI) + React/TypeScript.

[![CI](https://github.com/vitor2054moraes-sys/app-analise-grafica/actions/workflows/ci.yml/badge.svg)](https://github.com/vitor2054moraes-sys/app-analise-grafica/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.162-009688?logo=fastapi&logoColor=white)
![React 18](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-5.6-3178C6?logo=typescript&logoColor=white)
![Tests](https://img.shields.io/badge/tests-500%2B%20offline-2E7D32)

🇧🇷 [Leia em português](README.md) · The user interface is in Portuguese.

![The chart with pattern analysis on: a double top recognized, breakout levels, the classic target and the historical rate next to the base rate](docs/imagens/grafico.png)

## The idea
See where big money is going and what usually happens next, **without pretending to know more than the data shows**.
Every probability is shown next to its base rate, validated out-of-sample and corrected for multiple comparisons. When
there is no statistical edge, the screen says so.

## What it does
- **Where capital is going:**
  - an estimated buy − sell balance over 7 windows, from 1 day to 10 years;
  - 13F filings of active managers and spot crypto ETFs;
  - large intraday trades.

  The limits of that data (it is an estimate, and 13F filings lag) are shown at the top of the panel.
- **Risk × return and market fear:** Sharpe, Sortino, max drawdown, VaR/CVaR and beta, plus a fear index with every
  component visible.
- **Full chart:** 1-minute to monthly bars over the whole history. Pattern analysis recognizes 15 chart patterns and
  shows where each number comes from.
- **Setups:** backtests of 24 classic trading setups on both sides, with costs, each one tested against chance.
- **World and inflation:** geopolitical risk in the news (GPR index), IPCA, IGP-M, CPI and real rates in Brazil and the US.
- **Import from B3:** the trades spreadsheet from the Brazilian exchange's investor portal loads into the portfolio at once, with
  sales and results per month. The file is read in the browser and never reaches the server. The app does not compute taxes.
- **Relationship map and simulated portfolio:** which assets move together, and practice with fictitious money (in the
  browser only, no broker).
- **Screener:** formulas in the app's own language (`ifr(14) < 30 e fechamento > mm(fechamento, 200)`, or
  `ta.rsi(close, 14) < 30 and close > ta.sma(close, 200)`) over the 500 largest stocks, crypto or a portfolio.
- **Liquidity, portfolios and alerts:** liquidity zones, a live crypto order book, and moving-average, zone and
  price-target alerts, also by e-mail.

## Three parts defended in depth
This is a large app. These three parts show the reasoning end to end. The problem, the solution, what breaks without
it, and the test for each are in [docs/defesa_tecnica.md](docs/defesa_tecnica.md) (Portuguese).

1. **Out-of-sample validation:**
   - no look-ahead;
   - triple-barrier outcomes against the base rate;
   - date-based walk-forward with purging;
   - Benjamini-Hochberg correction and stability across both halves of the history.

   Negative results are published: classic exhaustion signals reach an AUC of 0.51; 2 of 75 chart patterns survive the
   correction; 0 of 48 setups beat chance.
2. **Incremental cache:**
   - Yahoo keeps only 7 days of 1-minute bars, so the app accumulates history and NEVER replaces it with the new chunk
     when a read fails;
   - per-key and cross-process locks, atomic writes and single-flight computation;
   - stale-while-revalidate only at the edge, with the data's age in a response header.
3. **A formula language with no `eval`:**
   - Python's `ast` only builds the tree, and each node is checked against a closed allow-list;
   - types are checked before evaluation, with size limits;
   - evaluation is vectorized, with no look-ahead.

## Engineering
- **Layers with an explicit dependency rule:**

  | Layer | Role |
  |---|---|
  | `api/rotas.py` | thin HTTP |
  | `api/servicos.py` | use cases |
  | `analise/` | pure functions |
  | `dados/` | all I/O |

  Each panel fails on its own: a data source that is down becomes a warning in that panel only.
- **Decisions on record:** 37 architecture decision records in [docs/arquitetura.md](docs/arquitetura.md).
- **Security:** the app has client accounts and personal data, so it has:
  - deny-by-default access, with every route declaring its role and a test walking all of them;
  - TOTP 2FA;
  - an HMAC-chained audit log;
  - LGPD rights;
  - gitleaks, Semgrep and Trivy.
- **Windows and Linux:**
  - the secrets vault is swappable (Windows DPAPI, or AES-256-GCM with a master key from a secrets manager);
  - the data folder is configurable;
  - CI runs the tests and the front-end build on both.
- **Front end:**
  - React 18 with strict TypeScript and TanStack Query (one query per panel);
  - lazily loaded tabs;
  - charts with a colorblind-safe palette, light and dark themes and an accessible table for each chart.

## How to run

**Windows:**
```powershell
powershell -ExecutionPolicy Bypass -File .\instalar.ps1   # venv, pinned dependencies and the front-end build
powershell -ExecutionPolicy Bypass -File .\iniciar.ps1    # opens http://127.0.0.1:8765
```

**Linux:**
```bash
python3.12 -m pip install -r requirements.txt -r requirements-linux.txt -c requirements-travado.txt
(cd web && npm ci && npm run build)
export ANALISE_CHAVE_MESTRA="$(python -m analisegrafica chave-mestra | tail -n 1)"   # in the cloud: from a secrets manager
python -m analisegrafica app
```

Tests: `python -m pytest -q` (more than 500, offline); in `web/`, `npm run typecheck` and `npm run teste`.

## Data and limits
- **Sources:** Yahoo Finance (through `yfinance`), the SEC (13F and Form 4), FINRA, FRED, Nasdaq, Deribit, Hyperliquid,
  OKX, DefiLlama and BGeometrics.
- **Personal, non-commercial use.** Yahoo Finance has no official API. The app makes few requests and caches them on
  disk. Commercial use would need a licensed data provider behind the same interface (`analisegrafica/dados/`).
- **Estimates:** the buy × sell side is estimated from bar prices and volumes (BVC), not from the order book. 13F
  filings are quarterly and arrive up to 45 days later.
- **Not investment advice.** The app describes data and conditions and never says "buy" or "sell".

## About
A personal project, built in short sessions with AI assistance (Claude Code) as a pair programmer. The requirements and
decisions are the author's and are recorded in the ADRs. Review agents checked the code, and their findings became tests.
The 2FA QR code is an in-house implementation, checked against a reference library. Why, and the trade-off, are in
[docs/defesa_tecnica.md](docs/defesa_tecnica.md).

## License
[MIT](LICENSE). Third-party code in `analisegrafica/dados/terceiros/` keeps its own license (also MIT, `LICENSE-trader-skill`).
The intro page fonts, Source Serif 4 and Libre Franklin, are under the SIL Open Font License 1.1
(`web/src/funcionalidades/apresentacao/fontes/OFL-SourceSerif4.txt` and `OFL-LibreFranklin.txt`). Market data stays under each source's terms (see above).
