-- Sample data for development. Never load this in production: the password is public.

-- Sample user: demo@example.com / password123
-- Cash is what the transactions below leave: 10000 - 1501 - 601 - 2401
INSERT INTO users (email, username, hashed_password, full_name, cash_balance) VALUES
('demo@example.com', 'demouser', '$2b$12$aBUK9mevjRCCow60cRtmRuVCWDyO8IIF8zfay0XGccHTzWz10ESce', 'Demo User', 5497.00);

INSERT INTO transactions (user_id, transaction_type, symbol, quantity, price, total_amount, fees, notes) VALUES
(1, 'DEPOSIT', NULL, NULL, NULL, 10000.00, 0.00, 'Initial deposit'),
(1, 'BUY', 'AAPL', 10, 150.00, 1500.00, 1.00, 'Apple Inc'),
(1, 'BUY', 'GOOGL', 5, 120.00, 600.00, 1.00, 'Alphabet Inc'),
(1, 'BUY', 'MSFT', 8, 300.00, 2400.00, 1.00, 'Microsoft Corp');

-- Holdings that result from the transactions above
INSERT INTO stock_holdings (user_id, symbol, quantity, average_cost) VALUES
(1, 'AAPL', 10, 150.00),
(1, 'GOOGL', 5, 120.00),
(1, 'MSFT', 8, 300.00);

INSERT INTO watchlists (user_id, symbol, target_price, notes) VALUES
(1, 'TSLA', 200.00, 'Waiting for better entry point'),
(1, 'NVDA', 450.00, 'Interested in AI exposure'),
(1, 'AMD', 100.00, 'Good value play');
