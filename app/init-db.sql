-- init_db.sql

DROP TABLE IF EXISTS users, orders, events;

-- Simple users table
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now()
);

INSERT INTO users (name, email) VALUES
('Alice', 'alice@example.com'),
('Bob', 'bob@example.com'),
('Charlie', 'charlie@example.com');

-- Orders table with JSONB payload
CREATE TABLE orders (
    id SERIAL PRIMARY KEY,
    user_id INT REFERENCES users(id),
    order_data JSONB NOT NULL,
    placed_at TIMESTAMPTZ DEFAULT now()
);

INSERT INTO orders (user_id, order_data) VALUES
(1, '{"items": [{"product": "Apple", "qty": 2}, {"product": "Orange", "qty": 3}], "total": 25.5}'),
(2, '{"items": [{"product": "Banana", "qty": 5}], "total": 10.0}');

-- Events table with a mix of data types
CREATE TABLE events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT,
    metadata JSONB,
    occurred_at TIMESTAMPTZ DEFAULT now()
);

INSERT INTO events (name, metadata) VALUES
('login', '{"device": "mobile", "location": "AU"}'),
('purchase', '{"device": "web", "amount": 50}');
