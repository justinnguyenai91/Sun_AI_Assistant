-- B03a: doi ban trong cung transaction voi luc dung -> nguoi doc luon thay ban cu hoac ban moi,
-- khong bao gio thay schema thieu bang.
DROP SCHEMA IF EXISTS mes_core CASCADE;
ALTER SCHEMA mes_core_new RENAME TO mes_core;
