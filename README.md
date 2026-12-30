# Trading Portfolio Tracker

[![CI](https://github.com/davidh052/trading-portfolio/actions/workflows/ci.yml/badge.svg)](https://github.com/davidh052/trading-portfolio/actions/workflows/ci.yml)

A full-stack paper-trading app: deposit simulated cash, buy and sell stocks at current market prices, and track gains and losses. Built with Python (FastAPI), React, and PostgreSQL.

## Features

### Core Features
- User authentication and authorization (JWT)
- Current stock quotes, price history and company info, fetched on demand
- Buy/Sell transactions priced by the server, with automatic portfolio updates
- Portfolio performance analytics (total value, gains/losses, returns)
- Transaction history
- Stock search, and a watchlist with target prices

### Advanced Features (TODO)
- Live streaming prices (the WebSocket endpoint accepts subscriptions but doesn't send prices yet)
- Multiple portfolios per user
- Database migrations (the schema is currently `database/schema.sql`)
- Portfolio performance metrics (Sharpe ratio, beta, diversification score)
- Historical portfolio value charts
- Price alerts for watchlist stocks
- Export portfolio data (CSV, PDF)
- Dark mode

## Tech Stack

**Backend:**
- Python 3.10+
- FastAPI (REST API)
- SQLAlchemy (ORM)
- PostgreSQL (Database)
- JWT authentication

**Frontend:**
- React 18
- React Router (Navigation)
- Zustand (State management)
- Recharts (Data visualization)
- Tailwind CSS (Styling)
- Axios (HTTP client)

**External APIs:**
- Yahoo Finance via yfinance (stock data), with Alpha Vantage as an optional backup for quotes

## Project Structure

```
.
├── backend/
│   ├── app/
│   │   ├── api/              # API route handlers
│   │   ├── models/           # SQLAlchemy models
│   │   ├── services/         # Trading rules and market data
│   │   └── database.py       # Database configuration
│   ├── tests/                # Backend tests
│   ├── main.py               # FastAPI app entry point
│   └── requirements.txt      # Python dependencies
├── frontend/
│   ├── src/
│   │   ├── components/       # React components
│   │   ├── pages/            # Page components
│   │   ├── services/         # API client
│   │   └── store/            # Auth state (Zustand)
│   ├── public/               # Static files
│   └── package.json          # Node dependencies
├── database/
│   ├── schema.sql            # Database schema
│   └── seed.sql              # Sample data
├── infra/                    # Terraform for AWS
└── docker-compose.yml        # Docker setup for PostgreSQL
```

## Getting Started

### Prerequisites
- Python 3.10+
- Node.js 18+
- Docker (for PostgreSQL)
- Alpha Vantage API key (optional)

### Quick Start

1. **Start the database**
   ```bash
   docker-compose up -d
   ```

2. **Start the backend**
   ```bash
   cd backend
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   test -f .env || echo "SECRET_KEY=$(openssl rand -hex 32)" > .env
   uvicorn main:app --reload
   ```

3. **Start the frontend** (in a new terminal)
   ```bash
   cd frontend
   npm install
   npm start
   ```

4. **Access the application**
   - Frontend: http://localhost:3000
   - Backend API: http://localhost:8000
   - API Docs: http://localhost:8000/docs
   - Sample login (local only): `demo@example.com` / `password123`

## API Documentation

Once the backend is running, visit:
- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

## Database Schema

Key tables:
- `users` - User accounts
- `transactions` - Buy/Sell/Deposit/Withdrawal records
- `stock_holdings` - Current stock positions per user
- `watchlists` - Stocks users are watching

## Development Roadmap

### Phase 1: Core Functionality
- [X] Project setup and structure
- [X] User authentication (register, login, JWT)
- [X] Transaction management (buy/sell/deposit/withdrawal)
- [X] Basic portfolio analytics

### Phase 2: Real-time Features
- [X] Stock search integration with external API
- [X] Portfolio valued at current prices on page load
- [X] Watchlist with target prices
- [ ] WebSocket streaming of live prices
- [ ] Alerts when a target price is reached

### Phase 3: Analytics & Visualization
- [X] Stock price history charts (Recharts)
- [ ] Portfolio performance charts
- [ ] Historical performance tracking
- [ ] Portfolio metrics (Sharpe ratio, returns, etc.)
- [ ] Transaction history with filters

### Phase 4: Polish & Deploy
- [X] Backend tests (pytest)
- [ ] Frontend tests (React Testing Library)
- [ ] Loading states and UX improvements
- [X] AWS infrastructure (Terraform)
- [X] CI (lint, tests, build)
- [ ] Automatic deploys on merge


## Contributing

This is a portfolio project. Feel free to fork and customize for your own use.

