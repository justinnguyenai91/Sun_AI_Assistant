-- B03a: dung mes_core_new ben canh mes_core, doi ten o core_99_swap.sql.
-- build_core.py boc ca bo core_*.sql trong MOT transaction: loi o bat ky file nao -> ROLLBACK,
-- mes_core cu nguyen ven va khong con mes_core_new do dang.
-- Chi DROP dung ten hang mes_core_new (test kiem moi cau DROP SCHEMA trong thu muc nay).
DROP SCHEMA IF EXISTS mes_core_new CASCADE;
CREATE SCHEMA mes_core_new;
