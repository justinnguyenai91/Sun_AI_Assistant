--
-- PostgreSQL database dump
--

\restrict KL2YRzFaRUmoLmaqwLU9hIggrWcLipausIWn9NiuEahoZTs71a7EeZ2aDE1Yoa7

-- Dumped from database version 16.11
-- Dumped by pg_dump version 16.11

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: t_loss_cause; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_loss_cause (
    loss_cause_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    loss_cause character varying(255) NOT NULL,
    productivity character varying(255),
    classification character varying(255) NOT NULL,
    loss_cls character varying(255) NOT NULL,
    loss_master_id bigint,
    loss_master_factory_code character varying(255),
    loss_type character varying(255) NOT NULL
);


--
-- Name: t_md_bom; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_bom (
    i_bom_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_status character varying(255),
    i_bom_version character varying(255),
    i_bom_version_parent character varying(255),
    i_cal_type character varying(255),
    i_loss double precision,
    i_remark character varying(255),
    i_revision_drawing character varying(255),
    i_stand_qty double precision,
    i_state_parent character varying(255) NOT NULL,
    supplier character varying(255),
    i_test_qty double precision,
    i_test_qty_parent double precision,
    i_valid_from character varying(255),
    approval_id bigint,
    approval_factory_code character varying(255),
    material_child_code_id bigint,
    child_factory_code character varying(255),
    i_dev_status character varying(255) NOT NULL,
    material_parent_code_id bigint,
    parent_factory_code character varying(255),
    i_scrap_qty double precision
);


--
-- Name: t_md_defect_symptom_detail; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_defect_symptom_detail (
    i_symptom_detail_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_code character varying(255) NOT NULL,
    name character varying(255),
    sort_order integer,
    symptom_class_id bigint,
    symptom_class_factory_code character varying(255)
);


--
-- Name: t_md_equipment_code; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_equipment_code (
    i_equipment_code_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_code character varying(255) NOT NULL,
    i_description character varying(255),
    i_name character varying(255) NOT NULL,
    attached_file_pks character varying(255),
    i_equipment_spec character varying(255) NOT NULL,
    i_remark character varying(255),
    i_equipment_group_id bigint,
    group_i_factory_code character varying(255),
    i_equipment_type character varying(255) NOT NULL,
    maker_code_id bigint,
    maker_factory_code character varying(255),
    i_unit bigint,
    unit_i_factory_code character varying(255),
    vendor_code_id bigint,
    vendor_factory_code character varying(255)
);


--
-- Name: t_md_equipment_group; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_equipment_group (
    i_equipment_group_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_code character varying(255) NOT NULL,
    i_description character varying(255),
    i_name character varying(255) NOT NULL,
    i_remark character varying(255)
);


--
-- Name: t_md_equipment_id; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_equipment_id (
    i_equipment_id_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_code character varying(255) NOT NULL,
    attached_file_pks character varying(255),
    i_equipment_asset character varying(255),
    i_equipment_model character varying(255),
    i_equipment_seq_by_equip character varying(255),
    i_equipment_seq_by_line character varying(255),
    i_equipment_serial character varying(255),
    i_equipment_spec character varying(255) NOT NULL,
    i_loss_mngt boolean,
    i_mch_mngt boolean,
    i_name character varying(255) NOT NULL,
    i_remark character varying(255),
    i_rfid_code character varying(255),
    i_equipment_code_id bigint NOT NULL,
    code_i_factory_code character varying(255) NOT NULL,
    i_equipment_group_id bigint,
    group_i_factory_code character varying(255),
    i_equipment_line_id bigint,
    line_i_factory_code character varying(255),
    i_equipment_part_id bigint,
    part_i_factory_code character varying(255),
    i_equipment_plant_id bigint,
    plant_i_factory_code character varying(255),
    i_equipment_process_id bigint,
    process_i_factory_code character varying(255),
    i_equipment_status character varying(255),
    i_equipment_team_id bigint,
    team_i_factory_code character varying(255),
    i_equipment_workstation_id bigint,
    workstation_i_factory_code character varying(255),
    i_cavity double precision
);


--
-- Name: t_md_factory; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_factory (
    factory_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_name character varying(255),
    i_rank integer,
    i_address character varying(255),
    i_email character varying(255),
    i_fax character varying(255),
    i_phone character varying(255),
    i_tax_address character varying(255),
    i_tax_code character varying(255),
    i_full_name character varying(255)
);


--
-- Name: t_md_flatting_bom; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_flatting_bom (
    i_bom_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone,
    i_dte_log_u timestamp without time zone,
    i_usr_log_i character varying(255),
    i_usr_log_u character varying(255),
    i_version integer,
    i_state character varying(255),
    i_status character varying(255),
    i_bom_version character varying(255),
    i_bom_version_parent character varying(255),
    i_cal_type character varying(255),
    i_loss double precision,
    i_remark character varying(255),
    i_revision_drawing character varying(255),
    i_state_parent character varying(255),
    supplier character varying(255),
    i_test_qty double precision,
    i_test_qty_parent double precision,
    i_valid_from character varying(255),
    approval_id bigint,
    approval_factory_code character varying(255),
    material_child_code_id bigint,
    child_factory_code character varying(255),
    i_dev_status character varying(255),
    material_parent_code_id bigint,
    parent_factory_code character varying(255) DEFAULT 'NULL::character varying'::character varying,
    level integer,
    material_top_model_code_id bigint,
    top_model_factory_code character varying(255) DEFAULT 'NULL::character varying'::character varying,
    total_qty double precision,
    i_scrap_qty double precision
);


--
-- Name: t_md_group; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_group (
    group_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_code character varying(255) NOT NULL,
    i_description character varying(255),
    i_name character varying(255) NOT NULL,
    i_rank integer,
    team_id bigint,
    team_i_factory_code character varying(255)
);


--
-- Name: t_md_line; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_line (
    line_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_code character varying(255) NOT NULL,
    i_description character varying(255),
    i_name character varying(255) NOT NULL,
    i_rank integer,
    part_id bigint,
    part_i_factory_code character varying(255),
    process_type character varying(255),
    prod_group character varying(255),
    i_stock_id bigint,
    stock_i_factory_code character varying(255),
    fmb_yn character varying(255)
);


--
-- Name: t_md_loss_master; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_loss_master (
    loss_master_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    loss_item character varying(255) NOT NULL,
    classification character varying(255) NOT NULL,
    loss_cls character varying(255) NOT NULL,
    loss_type character varying(255) NOT NULL
);


--
-- Name: t_md_material_group; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_material_group (
    i_material_group_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_code character varying(255) NOT NULL,
    i_description character varying(255),
    i_name character varying(255) NOT NULL
);


--
-- Name: t_md_material_master; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_material_master (
    i_material_master_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_code character varying(255) NOT NULL,
    i_description character varying(255),
    i_name character varying(255) NOT NULL,
    i_rank integer,
    i_change_cycle integer,
    i_expire_day integer,
    i_material_id character varying(255),
    i_packing_size integer,
    i_purchaser character varying(255),
    i_qc_status character varying(255),
    i_remark character varying(255),
    i_safety_stock integer,
    i_material_spec character varying(255),
    i_transit_time integer,
    i_convert_unit bigint,
    convert_i_factory_code character varying(255),
    i_detail_proc character varying(255),
    i_dom_exp character varying(255) NOT NULL,
    i_gi_unit character varying(255),
    i_main_unit bigint,
    main_i_factory_code character varying(255),
    i_material_group_id bigint,
    mg_i_factory_code character varying(255),
    i_material_type character varying(255) NOT NULL,
    i_mrp_controller bigint,
    mrp_i_factory_code character varying(255),
    i_mrp_type character varying(255) NOT NULL,
    i_price_control character varying(255) NOT NULL,
    i_prod_type character varying(255) NOT NULL,
    i_qc_size character varying(255),
    i_status character varying(255) NOT NULL,
    i_stock_id bigint,
    stock_i_factory_code character varying(255),
    i_unit_id_id bigint,
    unit_i_factory_code character varying(255),
    i_model_code character varying(255),
    i_max_capa_stock double precision,
    i_moq double precision,
    attached_file_pks character varying(255),
    i_convert_purchase_unit double precision,
    i_purchase_unit bigint,
    i_purchase_unit_factory_code character varying(255),
    i_tax_rate_id bigint,
    i_tax_rate_factory_code character varying(255),
    i_account_code integer,
    i_additional_code text,
    i_convert_rate double precision,
    i_spare_part_type character varying(255),
    i_product_group character varying(255),
    i_product_type character varying(255)
);


--
-- Name: t_md_part; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_part (
    part_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_code character varying(255) NOT NULL,
    i_description character varying(255),
    i_name character varying(255) NOT NULL,
    i_rank integer,
    group_id bigint,
    group_i_factory_code character varying(255)
);


--
-- Name: t_md_plant; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_plant (
    plant_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_code character varying(255) NOT NULL,
    i_description character varying(255),
    i_name character varying(255) NOT NULL,
    i_rank integer,
    factory_id bigint,
    factory_i_factory_code character varying(255)
);


--
-- Name: t_md_process; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_process (
    process_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_code character varying(255) NOT NULL,
    barcode_yn character varying(255),
    description character varying(255),
    final_yn character varying(255),
    input_yn character varying(255),
    prod_plan character varying(255),
    i_rank integer,
    tack_time_yn character varying(255),
    line_id bigint,
    line_i_factory_code character varying(255),
    name character varying(255) NOT NULL
);


--
-- Name: t_md_production_order; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_production_order (
    i_prod_order_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_actual_end_time timestamp without time zone,
    i_actual_qty double precision,
    i_actual_start_time timestamp without time zone,
    i_bal_qty double precision,
    i_defect_qty double precision,
    i_plan_end_time timestamp without time zone,
    html_content oid,
    i_operatioin character varying(255),
    i_plan_date character varying(255),
    i_plan_id character varying(255),
    i_plan_qty double precision,
    i_prod_order_no character varying(255),
    i_plan_start_time timestamp without time zone,
    i_tact_time double precision,
    i_target_qty double precision,
    i_teco_remark character varying(255),
    i_top_po character varying(255),
    approval_id bigint,
    approval_factory_code character varying(255),
    i_apr_status character varying(255) NOT NULL,
    line_id bigint,
    line_factory_code character varying(255),
    model_id bigint,
    model_id_factory_code character varying(255),
    plant_id bigint,
    plant_factory_code character varying(255),
    i_po_type character varying(255) NOT NULL,
    i_process character varying(255) NOT NULL,
    i_prod_status character varying(255) NOT NULL,
    i_teco character varying(255),
    top_model_id bigint,
    top_model_id_factory_code character varying(255),
    i_prod_order_operation_status_id bigint,
    i_prod_order_operation_status_factory_code character varying(255),
    i_shipping_forecast_factory_code character varying(255),
    i_shipping_forecast_id bigint,
    i_manpower double precision
);


--
-- Name: t_md_supplier; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_supplier (
    i_supplier_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_code character varying(255) NOT NULL,
    i_description character varying(255),
    i_name character varying(255) NOT NULL,
    i_rank integer
);


--
-- Name: t_md_team; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_team (
    team_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_code character varying(255) NOT NULL,
    i_description character varying(255),
    i_name character varying(255) NOT NULL,
    i_rank integer,
    plant_id bigint,
    plant_i_factory_code character varying(255)
);


--
-- Name: t_md_work_station; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_work_station (
    workstation_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_code character varying(255) NOT NULL,
    i_description character varying(255),
    i_name character varying(255) NOT NULL,
    i_rank integer,
    reflect character varying(255),
    loss_calculation character varying(255),
    process_id bigint,
    pr_i_factory_code character varying(255)
);


--
-- Name: t_partner_code; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_partner_code (
    i_partner_code_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_code character varying(255) NOT NULL,
    i_address character varying(255) NOT NULL,
    i_email character varying(255),
    i_english_name character varying(255) NOT NULL,
    i_fax character varying(255),
    i_national_name character varying(255) NOT NULL,
    i_phone character varying(255),
    i_pic character varying(255),
    i_representative character varying(255),
    i_tax_address character varying(255),
    i_tax_code character varying(255),
    i_currency character varying(255),
    i_incoterm character varying(255),
    i_partner_group_id bigint,
    i_partner_group_factory_code character varying(255),
    i_payment character varying(255),
    i_trade_type character varying(255) NOT NULL,
    i_type character varying(255) NOT NULL,
    i_vat character varying(255),
    i_edi_type character varying(255),
    i_intertradecode character varying(255),
    i_business_registration_no character varying(255),
    i_establishment_date character varying(255),
    i_operating_period integer,
    i_registered_business_scope text,
    i_account_name character varying(255),
    i_account_number character varying(255),
    i_branch character varying(255),
    i_site_verification_date character varying(255),
    verified_by_pks character varying(255),
    i_verification_notes text,
    approval_id bigint,
    approval_factory_code character varying(255),
    i_approval_status character varying(255),
    attached_file_pks character varying(255)
);


--
-- Name: t_production_scan; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_production_scan (
    i_scan_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_act_tt double precision,
    i_cancel_time timestamp without time zone,
    cancel_type character varying(255),
    final_yn character varying(255),
    input_yn character varying(255),
    i_reason_cancle_detail character varying(255),
    -- DEFAULT 'Y' chi co trong test (B08e2: ca cu khong ghi reflect van la luot hop le); dump that khong co default
    i_reflect character varying(255) DEFAULT 'Y',
    i_remark character varying(255),
    i_scan_date character varying(255),
    i_scan_time timestamp without time zone NOT NULL,
    scan_type character varying(255),
    i_serial_qty double precision,
    box_label_id bigint,
    box_label_factory_code character varying(255),
    i_prod_order_id bigint,
    i_prod_order_factory_code character varying(255),
    i_reason_cancel_type character varying(255),
    serial_label_id bigint,
    serial_label_factory_code character varying(255),
    workstation_id bigint,
    workstation_i_factory_code character varying(255),
    i_shift character varying(255)
);


--
-- Name: t_md_shift_info; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_shift_info (
    i_shift_info_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    end_time time without time zone,
    start_time time without time zone,
    i_code character varying(255),
    i_work_form_id bigint,
    work_form_factory_code character varying(255)
);


--
-- Name: t_md_detail_time; Type: TABLE; Schema: public; Owner: -
-- MHM-P2b1: chep tu pg_restore -s backup TMS 2026-10-23_2200 (DJVN giong het)
--

CREATE TABLE public.t_md_detail_time (
    i_detail_time_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    end_time time without time zone,
    start_time time without time zone,
    i_shift_info_id bigint,
    shift_info_factory_code character varying(255),
    i_code character varying(255)
);


--
-- Name: t_md_stock; Type: TABLE; Schema: public; Owner: -
-- MHM-P2b1: chep tu pg_restore -s backup TMS 2026-10-23_2200 (DJVN giong het)
--

CREATE TABLE public.t_md_stock (
    i_stock_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_code character varying(255) NOT NULL,
    i_description character varying(255),
    i_name character varying(255) NOT NULL,
    i_rank integer,
    i_aging_day integer,
    i_over_aging_day integer,
    i_person_in_charge character varying(255),
    i_remark character varying(255),
    i_stock_type character varying(255),
    i_warehouse_type character varying(255),
    layout oid
);


--
-- Name: t_md_work_form; Type: TABLE; Schema: public; Owner: -
-- MHM-P2b1: chep tu pg_restore -s backup TMS 2026-10-23_2200 (DJVN giong het)
--

CREATE TABLE public.t_md_work_form (
    i_work_form_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    work_form_name character varying(255),
    work_form_no character varying(255)
);


--
-- Name: t_md_zone; Type: TABLE; Schema: public; Owner: -
-- MHM-P2b1: chep tu pg_restore -s backup TMS 2026-10-23_2200 (DJVN giong het)
--

CREATE TABLE public.t_md_zone (
    i_zone_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_code character varying(255) NOT NULL,
    i_description character varying(255),
    i_name character varying(255) NOT NULL,
    i_rank integer,
    i_capa_litmit integer,
    i_person_in_charge character varying(255),
    i_remark character varying(255),
    i_stock_id bigint,
    stock_i_factory_code character varying(255)
);


--
-- Name: t_process_defect; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_process_defect (
    process_defect_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    attached_file_pks character varying(255),
    defect_date character varying(255),
    reason character varying(255),
    symptom_detail_id bigint,
    symptom_detail_code character varying(255),
    register_type character varying(255),
    workstation_id bigint,
    workstation_factory_code character varying(255),
    input_type character varying(255),
    i_prod_order_plan_id bigint,
    i_prod_order_plan_factory_code character varying(255),
    shift character varying(255),
    defect_time timestamp without time zone,
    i_parameter character varying(255),
    i_value character varying(255)
);


--
-- Name: t_serial_process_defect; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_serial_process_defect (
    process_defect_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    label_id bigint,
    label_factory_code character varying(255)
);


--
-- Name: t_model_process_defect; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_model_process_defect (
    defect_qty double precision,
    process_defect_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_prod_order_plan_id bigint,
    i_prod_order_plan_factory_code character varying(255)
);


--
-- Name: t_part_defect; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_part_defect (
    part_defect_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    action_detail character varying(255),
    defect_date character varying(255) NOT NULL,
    defect_detail character varying(255),
    defect_qty double precision NOT NULL,
    action character varying(255) NOT NULL,
    defect_reason character varying(255) NOT NULL,
    line_id bigint,
    line_factory_code character varying(255),
    material_id bigint,
    material_factory_code character varying(255),
    prod_order_id bigint,
    prod_order_factory_code character varying(255),
    partner_code_id bigint,
    partner_factory_code character varying(255),
    shift character varying(255),
    fourmfactor character varying(255),
    defect_time timestamp without time zone,
    i_value character varying(255),
    process_id bigint,
    process_id_factory_code character varying(255),
    workstation_id bigint,
    workstation_id_factory_code character varying(255),
    i_equipment_parameter bigint,
    i_equipment_parameter_factory_code character varying(255),
    leader_employee_id bigint,
    leader_factory_code character varying(20),
    setter_employee_id bigint,
    setter_factory_code character varying(20),
    i_parent_qty double precision,
    i_scrap_qty double precision,
    i_stand_qty double precision
);


--
-- Name: t_part_defect_by_bom; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_part_defect_by_bom (
    part_defect_by_bom_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    action_detail character varying(255),
    defect_date character varying(255) NOT NULL,
    defect_detail character varying(255),
    defect_qty double precision NOT NULL,
    defect_time timestamp without time zone,
    i_parent_qty double precision,
    i_scrap_qty double precision,
    i_stand_qty double precision,
    i_value character varying(255),
    action character varying(255) NOT NULL,
    defect_reason character varying(255) NOT NULL,
    extract_from_part_defect_id bigint,
    extract_from_factory_code character varying(255),
    fourmfactor character varying(255),
    leader_employee_id bigint,
    leader_factory_code character varying(255),
    setter_employee_id bigint,
    setter_factory_code character varying(255),
    line_id bigint,
    line_factory_code character varying(255),
    material_id bigint,
    material_factory_code character varying(255),
    i_equipment_parameter bigint,
    i_equipment_parameter_factory_code character varying(255),
    process_id bigint,
    process_id_factory_code character varying(255),
    prod_order_id bigint,
    prod_order_factory_code character varying(255),
    shift character varying(255),
    partner_code_id bigint,
    partner_factory_code character varying(255),
    workstation_id bigint,
    workstation_id_factory_code character varying(255),
    i_month character varying(255)
);


--
-- Name: t_loss_time; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_loss_time (
    loss_time_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    attached_file_pks character varying(255),
    countermeasure character varying(255),
    loss_end_time timestamp without time zone NOT NULL,
    html_content oid,
    cm_input_time timestamp without time zone,
    loss_date character varying(255) NOT NULL,
    loss_time double precision NOT NULL,
    reason character varying(255),
    loss_start_time timestamp without time zone NOT NULL,
    loss_cause_id bigint,
    loss_cause_factory_code character varying(255),
    loss_pic_id bigint,
    loss_pic_factory_code character varying(255),
    loss_type character varying(255) NOT NULL,
    shift character varying(255),
    cm_pic_id bigint,
    cm_pic_factory_code character varying(255),
    input_type character varying(255)
);


--
-- Name: t_machine_loss; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_machine_loss (
    loss_time_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_equipment_id bigint,
    equipment_factory_code character varying(255),
    material_id bigint,
    material_factory_code character varying(255)
);


--
-- Name: t_production_loss; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_production_loss (
    loss_time_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_prod_order_id bigint,
    prod_order_factory_code character varying(255),
    serial_label_id bigint,
    serial_label_factory_code character varying(255),
    workstation_id bigint,
    workstation_factory_code character varying(255)
);


--
-- Name: t_md_work_calendar_summary; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_work_calendar_summary (
    i_work_calendar_summary_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    endresttime time without time zone,
    end_time time without time zone,
    over_time integer,
    over_type_type character varying(255),
    rest_time integer,
    startresttime time without time zone,
    start_time time without time zone,
    work_date character varying(255),
    work_time integer,
    process_id bigint,
    pr_i_factory_code character varying(255),
    i_shift_code character varying(255),
    i_group_code character varying(255),
    i_end_date_time timestamp without time zone,
    i_end_rest_date_time timestamp without time zone,
    i_end_shift_date_time timestamp without time zone,
    i_start_date_time timestamp without time zone,
    i_start_rest_date_time timestamp without time zone,
    i_start_shift_date_time timestamp without time zone,
    i_type character varying(255)
);


--
-- Name: t_md_work_calendar; Type: TABLE; Schema: public; Owner: -
-- (B03v3: ban khai lich — work_form_id -> t_md_shift_info cho khung ca; cot theo raw 20/09)
--

CREATE TABLE public.t_md_work_calendar (
    i_work_calendar_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    work_date character varying(255),
    process_id bigint,
    pr_i_factory_code character varying(255),
    work_form_id bigint,
    work_form_factory_code character varying(255)
);


--
-- Name: t_inspection_gr_result; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_inspection_gr_result (
    inspection_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    inspection_time timestamp without time zone,
    last_inspection_time timestamp without time zone,
    ng_qty double precision,
    qty double precision,
    remark character varying(255),
    sample_qty double precision,
    user_id bigint,
    user_factory_code character varying(255),
    qc_result character varying(255)
);


--
-- Name: t_stock_closing_report_closing_qty; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_stock_closing_report_closing_qty (
    stock_closing_report_closing_qty_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    bin character varying(255),
    closing_qty double precision,
    current_qty double precision,
    label_no character varying(255),
    lot_no character varying(255),
    material_code character varying(255),
    material_desc character varying(255),
    material_id character varying(255),
    month character varying(255),
    stock character varying(255),
    supplier character varying(255),
    unit_id character varying(255),
    zone character varying(255)
);


--
-- Name: t_line_stock_report_closing; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_line_stock_report_closing (
    line_stock_report_closing_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    closing_qty double precision,
    current_qty double precision,
    line character varying(255),
    lot_no character varying(255),
    material_code character varying(255),
    material_desc character varying(255),
    material_id character varying(255),
    month character varying(255),
    production_line character varying(255),
    supplier character varying(255),
    unit_id character varying(255),
    extract_by_bom character varying(255),
    extract_from character varying(255)
);


--
-- Name: t_supplier_stock_report_closing; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_supplier_stock_report_closing (
    supplier_stock_report_closing_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    closing_qty double precision,
    current_qty double precision,
    lot_no character varying(255),
    material_code character varying(255),
    material_desc character varying(255),
    material_id character varying(255),
    month character varying(255),
    production_supplier character varying(255),
    supplier character varying(255),
    unit_id character varying(255),
    material_name character varying(255)
);


--
-- Name: t_maintenance_stock_closing_report_closing_qty; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_maintenance_stock_closing_report_closing_qty (
    maintenance_stock_closing_report_closing_qty_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    bin character varying(255),
    closing_qty double precision,
    current_qty double precision,
    label_no character varying(255),
    lot_no character varying(255),
    material_code character varying(255),
    material_desc character varying(255),
    material_id character varying(255),
    month character varying(255),
    stock character varying(255),
    supplier character varying(255),
    unit_id character varying(255),
    zone character varying(255)
);


--
-- Name: t_md_uom; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_uom (
    i_uom_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_code character varying(255) NOT NULL,
    i_description character varying(255),
    i_name character varying(255) NOT NULL,
    i_global_standard_code character varying(255)
);


--
-- Name: t_good_issue_result; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_good_issue_result (
    gi_result_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    gi_qty double precision,
    bin_id bigint,
    bin_factory_code character varying(255),
    i_gi_plan_id bigint,
    gi_plan_factory_code character varying(255),
    label_id bigint,
    label_factory_code character varying(255),
    operation_type character varying(255),
    i_good_issue_date character varying(255),
    label_no character varying(255),
    label_detail_id bigint,
    label_detail_factory_code character varying(255)
);


--
-- Name: t_good_receipt_result; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_good_receipt_result (
    gr_result_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    lot_no character varying(255),
    bin_id bigint,
    bin_factory_code character varying(255),
    i_gr_plan_id bigint,
    gr_plan_factory_code character varying(255),
    label_id bigint,
    label_factory_code character varying(255),
    operation_type character varying(255),
    i_good_receipt_date character varying,
    i_good_receipt_qty numeric,
    label_no character varying,
    label_detail_id bigint,
    label_detail_factory_code character varying
);


--
-- Name: t_md_bin; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_bin (
    i_bin_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_code character varying(255) NOT NULL,
    i_description character varying(255),
    i_name character varying(255) NOT NULL,
    i_rank integer,
    i_capa_litmit integer,
    i_person_in_charge character varying(255),
    i_remark character varying(255),
    i_zone_id bigint,
    zone_i_factory_code character varying(255)
);


--
-- Name: t_md_good_issue_plan; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_good_issue_plan (
    i_gi_plan_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    actual_qty double precision,
    gi_no character varying(255),
    html_content oid,
    order_no character varying(255),
    plan_date character varying(255) NOT NULL,
    plan_id character varying(255),
    plan_qty double precision NOT NULL,
    remark character varying(255),
    teco_remark character varying(255),
    approval_id bigint,
    approval_factory_code character varying(255),
    app_status character varying(255),
    gi_status character varying(255),
    gi_type character varying(255) NOT NULL,
    material_id bigint,
    material_factory_code character varying(255),
    teco character varying(255)
);


--
-- Name: t_md_good_receipt_plan; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_good_receipt_plan (
    i_gr_plan_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    actual_qty double precision,
    gr_no character varying(255),
    html_content oid,
    order_no character varying(255),
    plan_date character varying(255) NOT NULL,
    plan_id character varying(255),
    plan_qty double precision NOT NULL,
    remark character varying(255),
    teco_remark character varying(255),
    approval_id bigint,
    approval_factory_code character varying(255),
    app_status character varying(255),
    gr_status character varying(255),
    gr_type character varying(255) NOT NULL,
    material_id bigint,
    material_factory_code character varying(255),
    teco character varying(255)
);


--
-- Name: t_md_production_gi_plan; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_production_gi_plan (
    i_gi_plan_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    line_id bigint,
    line_factory_code character varying(255),
    i_prod_order_id bigint,
    prod_order_factory_code character varying(255)
);


--
-- Name: t_md_production_gr_plan; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_production_gr_plan (
    i_gr_plan_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    line_id bigint,
    line_factory_code character varying(255),
    prod_order_id bigint,
    prod_order_factory_code character varying(255)
);


--
-- Name: t_md_purchase_gr_plan; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_purchase_gr_plan (
    pur_order_no character varying(255),
    i_gr_plan_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    supplier_id bigint,
    supplier_factory_code character varying(255),
    i_purchase_order_detail_id bigint,
    i_purchase_order_detail_factory_code character varying(255),
    i_currency character varying(255),
    i_exchange_rate double precision,
    i_nat_currency character varying(255),
    i_gr_planning_factory_code character varying(255),
    i_gr_planning_id bigint
);


--
-- Name: t_md_shipping_gi_plan; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_shipping_gi_plan (
    so_no character varying(255),
    i_gi_plan_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    supplier_id bigint,
    supplier_factory_code character varying(255),
    i_purchase_order_id bigint,
    purchase_order_factory_code character varying(255),
    i_shipping_forecast_id bigint,
    shipping_forecast_factory_code character varying(255),
    biz_object_type character varying(255),
    i_purchase_order_detail_id bigint,
    i_purchase_order_detail_factory_code character varying(255),
    exchangerate numeric(19,2),
    currency character varying(255),
    i_unit_price numeric(19,2)
);


--
-- Name: t_stock_movement; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_stock_movement (
    stock_movement_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    gr_date timestamp without time zone,
    gr_pic character varying(255),
    gr_qty double precision,
    last_gi_date timestamp without time zone,
    last_gi_pic character varying(255),
    stock_qty double precision,
    total_gi_qty double precision,
    bin_id bigint,
    bin_factory_code character varying(255),
    i_gr_plan_id bigint,
    gr_plan_factory_code character varying(255),
    label_id bigint,
    label_factory_code character varying(255),
    operation_type character varying(255),
    stock_status character varying(255)
);


--
-- Name: t_stock_movement_adjustment_history; Type: TABLE; Schema: public; Owner: -
-- (B04k: pg_restore -s tu TMS_backup_2026-09-28_2210.sql, DJVN giong het)
--

CREATE TABLE public.t_stock_movement_adjustment_history (
    stock_mov_adj_his_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    detail_reason character varying(255),
    gr_date timestamp without time zone,
    gr_pic character varying(255),
    gr_qty double precision,
    last_gi_date timestamp without time zone,
    last_gi_pic character varying(255),
    operation_date character varying(255),
    operation_no character varying(255),
    process_time timestamp without time zone,
    stock_qty double precision,
    stock_qty_change double precision,
    total_gi_qty double precision,
    bin_id bigint,
    bin_factory_code character varying(255),
    i_gi_plan_id bigint,
    gi_plan_factory_code character varying(255),
    i_gr_plan_id bigint,
    gr_plan_factory_code character varying(255),
    label_id bigint,
    label_factory_code character varying(255),
    line_id bigint,
    line_i_factory_code character varying(255),
    operation_type character varying(255),
    reason character varying(255),
    stock_movement_id bigint,
    stock_movement_factory_code character varying(255),
    stock_status character varying(255)
);


--
-- Name: t_hr_employee; Type: TABLE; Schema: public; Owner: -
-- KHOAN-412: bang nhan su tho ma fact_shift_workforce noi vao (chi i_code / i_name duoc
-- vao core, qua worker_code / worker_name — GS E168/E169). Ban pg_dump goc cua fixture
-- chua co bang nay; bo sung dung cac cot core_97 + phep tinh lai cua build_core dung.
CREATE TABLE public.t_hr_employee (
    i_hr_employee_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_code character varying(255),
    i_name character varying(255),
    i_hr_department_id bigint,
    i_job character varying(255),
    i_user_enroll_no character varying(255),
    i_user_enroll_name character varying(255),
    i_user_last_name character varying(255),
    i_user_sex character varying(255),
    i_user_hire_day character varying(255)
);


--
-- Name: t_label; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_label (
    label_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    label_no character varying(255),
    last_print_time timestamp without time zone,
    lot_no character varying(255),
    parent_label_no character varying(255),
    print_no integer,
    qty double precision,
    re_print_reason character varying(255),
    label_detail_id bigint,
    label_detail_factory_code character varying(255),
    label_type character varying(255)
);


--
-- Name: t_label_detail; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_label_detail (
    label_detail_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    country character varying(255),
    i_date character varying(255),
    generate_date character varying(255),
    generate_id character varying(255),
    generation_time timestamp without time zone,
    lot_no character varying(255),
    order_no character varying(255),
    print_status character varying(255),
    line_id bigint,
    line_factory_code character varying(255),
    i_material_id bigint,
    i_material_factory_code character varying(255),
    i_supplier_id bigint,
    supplier_factory_code character varying(255),
    remark character varying(255),
    reason character varying(255)
);


--
-- Name: t_user_action_log; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_user_action_log (
    i_user_action_log_id uuid NOT NULL,
    i_action_date character varying(255),
    i_action_type character varying(255),
    additional_info text,
    i_end_time_request timestamp without time zone,
    i_group_page_id character varying(255),
    i_method character varying(255),
    i_page_id character varying(255),
    i_param text,
    i_popup_id character varying(255),
    i_remote_address character varying(255),
    i_request_id character varying(255),
    i_start_time_request timestamp without time zone,
    i_table_id character varying(255),
    i_time_request bigint,
    i_url character varying(255),
    i_user_id character varying(255),
    i_widget_id character varying(255)
);


--
-- Name: t_inspection_gr_label_result; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_inspection_gr_label_result (
    inspection_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    gr_plan_inspection_id bigint,
    gr_plan_ins_factory_code character varying(255),
    label_id bigint,
    label_factory_code character varying(255)
);


--
-- Name: t_inspection_gr_plan_result; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_inspection_gr_plan_result (
    attached_file_pks character varying(255),
    sorted_qty double precision,
    inspection_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    action character varying(255),
    approval_id bigint,
    approval_factory_code character varying(255),
    app_status character varying(255),
    calculated_qc_result character varying(255),
    i_gr_plan_id bigint,
    gr_plan_factory_code character varying(255),
    production_date character varying(255),
    expiry_date character varying(255)
);


--
-- Name: t_md_gr_planning; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_gr_planning (
    i_currency character varying(255),
    i_exchange_rate double precision,
    i_receipt_date character varying(255),
    i_receipt_qty double precision,
    i_gr_plan_id bigint,
    i_factory_code character varying(255) NOT NULL,
    i_purchase_gr_plan_id bigint,
    i_purchase_gr_plan_factory_code character varying(255),
    i_purchase_order_detail_id bigint,
    i_purchase_order_detail_factory_code character varying(255),
    supplier_id bigint,
    supplier_factory_code character varying(255),
    plan_date character varying(255),
    plan_id character varying(255),
    i_dte_log_i timestamp without time zone,
    i_dte_log_u timestamp without time zone,
    i_usr_log_i character varying(255),
    i_usr_log_u character varying(255),
    i_version bigint,
    i_state character varying(255),
    plan_qty double precision,
    remark character varying(255),
    approval_id bigint,
    approval_factory_code character varying(255),
    app_status character varying(255),
    gr_status character varying(255),
    gr_type character varying(255),
    i_gr_planning_id bigint NOT NULL,
    material_id bigint,
    material_factory_code character varying(255),
    i_plan_id_line_no bigint
);


--
-- Name: t_maintenance_equipment; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_maintenance_equipment (
    maintenance_equipment_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    equipment_id bigint,
    equipment_factory_code character varying(255),
    pm_schedule_id bigint,
    pm_schedule_factory_code character varying(255)
);


--
-- Name: t_pm_result; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_pm_result (
    pm_result_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    actual_pm_date character varying(255),
    attached_file_pks character varying(255),
    pm_no character varying(255),
    approval_id bigint,
    approval_factory_code character varying(255),
    app_status character varying(255),
    maintenance_equipment_id bigint,
    equipment_factory_code character varying(255),
    i_maintenance_request_id bigint,
    maintenance_request_factory_code character varying(255),
    i_pm_result boolean,
    attached_file_pks_after character varying(255),
    department_id bigint,
    department_i_factory_code character varying(20),
    pm_plan_date character varying(255),
    attached_document_pks character varying(255)
);


--
-- Name: t_pm_schedule; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_pm_schedule (
    pm_schedule_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    notice boolean,
    notice_before integer,
    notice_pic character varying(255),
    plan_id character varying(255),
    pm_content character varying(255),
    pm_start_date character varying(255),
    notice_cycle character varying(255),
    pm_cycle character varying(255),
    pm_type character varying(255),
    department_id bigint,
    department_i_factory_code character varying(20),
    equipment_source character varying(255)
);


--
-- Name: t_md_daily_workforce_info; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_md_daily_workforce_info (
    i_daily_workforce_info_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_job character varying(255),
    i_work_date character varying(255) NOT NULL,
    i_employee_info_id bigint,
    i_employee_info_code character varying(255),
    i_line_id bigint,
    i_line_code character varying(255),
    i_shift character varying(255),
    i_hr_employee_id bigint,
    i_hr_employee_factory_code character varying(255),
    i_hr_department_id bigint,
    i_hr_department_factory_code character varying(255),
    process_id bigint,
    i_process_id_factory_code character varying(255),
    workstation_id bigint,
    i_workstation_factory_code character varying(255),
    i_work_form_id bigint,
    i_work_form_factory_code character varying(255),
    i_work_from character varying(255),
    i_work_to character varying(255),
    i_workfrom character varying(255),
    i_workto character varying(255)
);


--
-- Name: t_common_code; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_common_code (
    i_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_description character varying(255),
    i_group_id character varying(255) NOT NULL,
    i_group_name character varying(255) NOT NULL,
    i_code_name character varying(255) NOT NULL,
    i_rank integer,
    i_remark character varying(255),
    i_state character varying(255) NOT NULL
);


--
-- Name: t_iqc_defect_report; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_iqc_defect_report (
    iqc_defect_report_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    alert_qc_no character varying(255),
    answer_five character varying(255),
    answer_four character varying(255),
    answer_one character varying(255),
    answer_seven character varying(255),
    answer_six character varying(255),
    answer_three character varying(255),
    answer_two character varying(255),
    attached_file_pks character varying(255),
    checking_date character varying(255),
    iqc_defect_ng_attached_file_pks character varying(255),
    iqc_defect_ok_attached_file_pks character varying(255),
    inspection_qty double precision,
    lot_no character varying(255),
    lot_qty double precision,
    ng_qty double precision,
    preventive_action character varying(255),
    production_date character varying(255),
    release_date character varying(255),
    root_cause character varying(255),
    customer_id bigint,
    customer_factory_code character varying(255),
    material_id bigint,
    material_factory_code character varying(255),
    part_id bigint,
    part_factory_code character varying(255),
    supplier_id bigint,
    supplier_factory_code character varying(255),
    open_claim_date character varying(255),
    i_defect_id character varying(255),
    i_detail text,
    due_date character varying(255),
    is_send_email boolean DEFAULT false,
    preventive_action_non_detection character varying(255),
    remark character varying(255),
    root_cause_non_detection character varying(255),
    i_time_line character varying(255),
    i_time_line_start_time timestamp without time zone,
    i_factor character varying(255),
    user_id bigint,
    user_factory_code character varying(255),
    i_caused_by character varying(255)
);


--
-- Name: t_market_defect; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_market_defect (
    market_defect_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    attached_file_pks character varying(255),
    open_claim_date character varying(255),
    completion_date character varying(255),
    content text,
    ng_qty double precision,
    preventive_action text,
    processing_date character varying(255),
    remark text,
    report_code character varying(255),
    root_cause text,
    category character varying(255),
    material_master_id bigint,
    material_factory_code character varying(255),
    partner_code_id bigint,
    partner_factory_code character varying(255),
    partner_type character varying(255),
    user_id bigint,
    user_factory_code character varying(255),
    status character varying(255),
    preventive_action_non_detection text,
    root_cause_non_detection text,
    lot_no character varying(255),
    mileages character varying(255),
    claim_status character varying(255),
    motor_type character varying(255),
    due_date character varying(255),
    attached_file_not_good_pks character varying(255),
    attached_file_ok_pks character varying(255),
    i_defect_id character varying(255),
    i_how character varying(255),
    i_how_many character varying(255),
    is_send_email boolean DEFAULT false,
    i_time_line character varying(255),
    i_time_line_start_time timestamp without time zone,
    i_what character varying(255),
    i_when character varying(255),
    i_where character varying(255),
    i_who character varying(255),
    i_why character varying(255),
    i_factor character varying(255),
    i_factor_non_detection character varying(255)
);


--
-- Name: t_pqc_defect; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.t_pqc_defect (
    i_pqc_defect_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    attached_file_not_good_pks character varying(255),
    attached_file_ok_pks character varying(255),
    attached_file_pks character varying(255),
    i_open_claim_date character varying(255),
    i_defect_date character varying(255),
    i_defect_id character varying(255),
    i_defect_qty double precision,
    i_defect_time timestamp without time zone,
    i_detail text,
    i_due_date character varying(255),
    i_how character varying(255),
    i_how_many character varying(255),
    is_send_email boolean DEFAULT false,
    i_material_defect_qty double precision,
    preventive_action text,
    preventive_action_non_detection text,
    i_production_date character varying(255),
    i_production_qty double precision,
    i_remark text,
    root_cause text,
    root_cause_non_detection text,
    i_time_line character varying(255),
    i_time_line_start_time timestamp without time zone,
    i_value character varying(255),
    i_what character varying(255),
    i_when character varying(255),
    i_where character varying(255),
    i_who character varying(255),
    i_why character varying(255),
    i_action character varying(255),
    i_cause_detail_id bigint,
    i_cause_detail_factory_code character varying(255),
    i_defect_label_id bigint,
    i_defect_label_factory_code character varying(255),
    i_symptom_detail_id bigint,
    i_symptom_detail_facotyr_code character varying(255),
    i_equipment_parameter bigint,
    i_equipment_parameter_factory_code character varying(255),
    i_factor character varying(255),
    i_material_defect_id bigint,
    i_material_defect_factory_code character varying(255),
    user_id bigint,
    user_factory_code character varying(255),
    i_prod_order_id bigint,
    i_prod_order_factory_code character varying(255),
    i_replaced_label_id bigint,
    i_replaced_label_factory_code character varying(255),
    i_shift character varying(255),
    i_supplier_id bigint,
    i_supplier_factory_code character varying(255),
    i_workstation_id bigint,
    i_workstation_factory_code character varying(255)
);


--
-- Name: t_period_closing; Type: TABLE; Schema: public; Owner: -
-- (B09a: pg_restore -s tu TMS_backup_2026-09-28_2210.sql, DJVN_backup_2026-09-29_2230.sql giong het)
--

CREATE TABLE public.t_period_closing (
    period_closing_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    item character varying(255),
    month character varying(255),
    number_of_run integer,
    process character varying(255),
    process_time timestamp without time zone,
    status character varying(255),
    i_type character varying(255),
    start_time timestamp without time zone,
    i_period_closing_item_id bigint,
    i_period_closing_item_factory_code character varying(255)
);


--
-- Name: t_md_period_closing; Type: TABLE; Schema: public; Owner: -
-- (B09a: pg_restore -s tu TMS_backup_2026-09-28_2210.sql, DJVN giong het)
--

CREATE TABLE public.t_md_period_closing (
    i_period_closing_item_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_item character varying(255),
    i_rank integer,
    i_type character varying(255)
);


--
-- Name: t_md_purchase_order; Type: TABLE; Schema: public; Owner: -
-- (B40d1: pg_dump -s raw_tms_20261003, DJVN giong het)
--

CREATE TABLE public.t_md_purchase_order (
    i_purchase_order_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_description character varying(255),
    html_content oid,
    i_purchase_order_date character varying(255),
    i_purchase_order_no character varying(255),
    i_request_delivery_date character varying(255),
    approval_id bigint,
    approval_factory_code character varying(255),
    i_apr_status character varying(255),
    i_incoterm character varying(255),
    i_payment character varying(255),
    i_purchase_order_class character varying(255),
    i_purchase_order_type character varying(255),
    i_purchaser_id bigint,
    purchaser_factory_code character varying(255),
    i_vendor_id bigint,
    vendor_factory_code character varying(255),
    i_purchase_order_status character varying(255),
    i_edi_status character varying(255),
    i_department_factory_code character varying(255),
    i_department_id bigint,
    i_requester_id bigint,
    requester_factory_code character varying(255)
);


--
-- Name: t_md_purchase_order_detail; Type: TABLE; Schema: public; Owner: -
-- (B40d1: pg_dump -s raw_tms_20261003, DJVN giong het)
--

CREATE TABLE public.t_md_purchase_order_detail (
    i_purchase_order_detail_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    i_currency character varying(255),
    i_exchange_rate double precision,
    i_quantity double precision,
    i_nat_currency character varying(255),
    i_national_amount double precision,
    i_number integer,
    i_convert_unit_qty double precision,
    i_qty_by_purchase_unit double precision,
    i_remark character varying(255),
    i_request_amount double precision,
    i_tax_amount double precision,
    i_total double precision,
    i_unit_price double precision,
    i_uom character varying(255),
    i_material_master_id bigint,
    material_factory_code character varying(255),
    i_purchase_order_id bigint,
    purchase_order_factory_code character varying(255),
    i_tax_rate_id bigint,
    tax_rate_factory_code character varying(255),
    i_requester_id bigint,
    requester_factory_code character varying(255),
    i_department_id bigint,
    i_department_factory_code character varying(255)
);


--
-- Name: t_serial_label_verification, t_serial_label_construction, t_serial_label_verification_scan; Type: TABLE
-- (B10b-0c: pg_restore -s TMS_backup_2026-10-07_2100; KHONG chep PK (khoa 1-0..1 cua hai bang con) de test duoc
-- raw nhan dong)
--

CREATE TABLE public.t_serial_label_verification (
    serial_label_verification_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_dte_log_i timestamp without time zone NOT NULL,
    i_dte_log_u timestamp without time zone NOT NULL,
    i_usr_log_i character varying(255) NOT NULL,
    i_usr_log_u character varying(255) NOT NULL,
    i_version integer NOT NULL,
    i_state character varying(255) NOT NULL,
    actual_qty double precision,
    plan_qty double precision,
    serial_label_verification_type character varying(255) NOT NULL,
    e_pass_verification_id bigint,
    e_pass_verification_factory_code character varying(255),
    i_material_master_id bigint,
    material_factory_code character varying(255),
    serial_label_id bigint,
    serial_label_factory_code character varying(255),
    serial_label_construction_id bigint,
    serial_label_construction_factory_code character varying(255),
    workstation_id bigint,
    workstation_i_factory_code character varying(255)
);

CREATE TABLE public.t_serial_label_construction (
    construction_type character varying(255),
    serial_label_verification_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL
);

CREATE TABLE public.t_serial_label_verification_scan (
    scan_time timestamp without time zone,
    serial_label_verification_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    serial_label_no character varying(255)
);


--
-- Name: t_serial_label, t_serial_label_detail; Type: TABLE
-- (B10b-1a: information_schema raw_tms_20261008 — du cot; KHONG chep PK (khoa 1-1 voi t_label / t_label_detail) de
-- test duoc nhan serial trung / mo coi)
--

CREATE TABLE public.t_serial_label (
    epass_no character varying(255),
    label_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    label_detail_id bigint,
    serial_label_detail_factory_code character varying(255),
    i_type character varying(255)
);

CREATE TABLE public.t_serial_label_detail (
    label_detail_id bigint NOT NULL,
    i_factory_code character varying(255) NOT NULL,
    i_prod_order_id bigint,
    i_prod_order_factory_code character varying(255),
    generate_qty double precision,
    remain_qty double precision
);


--
-- PostgreSQL database dump complete
--

\unrestrict KL2YRzFaRUmoLmaqwLU9hIggrWcLipausIWn9NiuEahoZTs71a7EeZ2aDE1Yoa7

