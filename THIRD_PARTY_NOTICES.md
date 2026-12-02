# Third-party notices

Arta Blockchain Intelligence is proprietary software (see [LICENSE](LICENSE)). It depends on the following
open-source packages. They are installed from PyPI and **not** redistributed in this repository. Each package remains
under its own license.

| Package | License |
|---|---|
| fastapi | MIT |
| starlette | BSD-3-Clause |
| uvicorn | BSD-3-Clause |
| httpx, httpcore | BSD-3-Clause |
| anyio | MIT |
| pydantic, pydantic-core | MIT |
| python-dotenv | BSD-3-Clause |
| h11 | MIT |
| idna | BSD-3-Clause |
| certifi | MPL-2.0 (used unmodified) |
| pytest (development only) | MIT |

## Data

Market and on-chain data are provided by [CoinMarketCap.com](https://coinmarketcap.com) through the CoinMarketCap API
and are subject to the CoinMarketCap API Terms of Use. This repository does not contain or redistribute CoinMarketCap
data. Test fixtures in `tests/fixtures/` are synthetic: they reproduce response *shapes* with invented values.

Optional threat-intelligence enrichment loads Arta Blockchain's own public scam-token database (Arta Security Lab,
`github.com/artablok/crypto-security-research`) at runtime.
