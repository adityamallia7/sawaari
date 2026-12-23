-- setup_database.sql
-- Rebuilds the cab_management database from the design in the project report,
-- with the changes needed for live maps, plus sample data for a demo.
--
-- Run it in MySQL Command Line Client:   source C:/path/to/setup_database.sql
-- (use forward slashes / in the path, even on Windows)
--
-- Changes from the original design:
--   booked / booked_two : pickup and dest widened to VARCHAR(100) (real place names are long)
--   sc_payment.payment  : FLOAT(5,2) -> FLOAT(8,2) (old limit was Rs 999.99)
--
-- No FOREIGN KEY constraints on purpose: the original code deletes customers and drivers
-- while their old bookings still exist, which a foreign key would block.

DROP DATABASE IF EXISTS cab_management;
CREATE DATABASE cab_management;
USE cab_management;

CREATE TABLE customers (
    uid       CHAR(4)      NOT NULL PRIMARY KEY,
    name      VARCHAR(30)  NOT NULL,
    username  VARCHAR(30)  UNIQUE,
    passwd    VARCHAR(30)  NOT NULL,
    uphone    VARCHAR(15)  NOT NULL
);

CREATE TABLE driver (
    drid      CHAR(4)      UNIQUE,
    dname     VARCHAR(30),
    dphone    VARCHAR(15),
    rno       VARCHAR(30)  NOT NULL PRIMARY KEY,  -- vehicle registration no. = driver's login username
    passwd    VARCHAR(30)  NOT NULL
);

CREATE TABLE vehicle (
    rno       VARCHAR(30),
    color     CHAR(6)      DEFAULT 'white',
    ac        VARCHAR(8)   DEFAULT 'non-ac',
    vname     VARCHAR(30)  NOT NULL,
    INDEX (rno)
);

CREATE TABLE two_wheel (
    scid      CHAR(4)      NOT NULL PRIMARY KEY,
    bname     VARCHAR(30),
    type      VARCHAR(15),
    ftype     VARCHAR(15),
    name      VARCHAR(10),
    rno       VARCHAR(30)  UNIQUE,
    phone     VARCHAR(15),
    o_name    VARCHAR(30)  NOT NULL
);

CREATE TABLE booked (
    uid       CHAR(4),
    rno       VARCHAR(30),
    time      TIME,
    date      DATE,
    dest      VARCHAR(100),
    pickup    VARCHAR(100),
    pid       CHAR(6)      UNIQUE,
    distance  FLOAT(7,2),
    INDEX (uid), INDEX (rno)
);

CREATE TABLE booked_two (
    uid       CHAR(4),
    scid      CHAR(4),
    time      TIME,
    date      DATE,
    dest      VARCHAR(100),
    pickup    VARCHAR(100),
    pid       CHAR(6)      UNIQUE,
    distance  FLOAT(7,2),
    INDEX (uid), INDEX (scid)
);

CREATE TABLE payment (
    uid           CHAR(4),
    rno           VARCHAR(30),
    payment       FLOAT(8,2),
    payment_type  VARCHAR(20)  NOT NULL,
    offer         VARCHAR(30),
    discount      FLOAT(7,2),
    pid           CHAR(6)      UNIQUE,
    INDEX (uid), INDEX (rno)
);

CREATE TABLE sc_payment (
    uid       CHAR(4),
    scid      CHAR(4),
    payment   FLOAT(8,2),
    offer     VARCHAR(20),
    disc      FLOAT(7,2),
    ptype     VARCHAR(20),
    pid       CHAR(6)      UNIQUE,
    INDEX (uid), INDEX (scid)
);

-- ---------- Sample data for the demo ----------
-- IDs are numbers because the original code compares uid/drid without quotes.

INSERT INTO customers VALUES
    ('1001', 'Aditya',  'aditya', 'pass123', '9876500001'),
    ('1002', 'Meera',   'meera',  'pass123', '9876500002'),
    ('1003', 'Rahul',   'rahul',  'pass123', '9876500003');

INSERT INTO driver VALUES
    ('2001', 'Suresh Kumar', '9847000001', 'KL07AB1234', 'drive123'),
    ('2002', 'Anil Joseph',  '9847000002', 'KL07CD5678', 'drive123'),
    ('2003', 'Biju Thomas',  '9847000003', 'KL39EF9012', 'drive123'),
    ('2004', 'Faisal Rahman','9847000004', 'KL41GH3456', 'drive123');

INSERT INTO vehicle VALUES
    ('KL07AB1234', 'white',  'ac',     'Maruti Swift Dzire'),
    ('KL07CD5678', 'silver', 'ac',     'Toyota Etios'),
    ('KL39EF9012', 'white',  'non-ac', 'Hyundai Xcent'),
    ('KL41GH3456', 'black',  'ac',     'Toyota Innova');

INSERT INTO two_wheel VALUES
    ('3001', 'Honda',  'scooter', 'petrol',   'Activa 6G', 'KL07JK1111', '9847100001', 'Ramesh'),
    ('3002', 'Ather',  'scooter', 'electric', 'Ather 450', 'KL07LM2222', '9847100002', 'Nikhil'),
    ('3003', 'Bajaj',  'bike',    'petrol',   'Pulsar150', 'KL39NP3333', '9847100003', 'Joseph');

SELECT 'Database ready' AS status;
SHOW TABLES;
