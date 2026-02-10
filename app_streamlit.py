import json
from datetime import datetime
import streamlit as st
from core.immuno_tracking import append_event, load_patient_events, now_iso

from core.i18n import I18N
from core.calc_autologo import cd34_basales_abs, cd34kg_from_volemias, project_cd34kg, decision_by_final_cd34
from core.calc_alogenico import cd34kg_ml, cd3kg_final, tnc_kg_final, project_cd34kg_ml
from core.calc_immuno import next_level_timedelta
from core.immuno_engine import recommend
from core.db_tdm import init_db, upsert_patient, list_patients, add_level, get_levels, get_patient, update_patient_targets, delete_level, update_level
from core.tdm_rules import TARGETS_DEFAULT, in_range, next_due
from core.ttr import rosendaal_ttr
import pandas as pd
import altair as alt

st.set_page_config(page_title="Trasplante TCPH", layout="wide")

if "lang" not in st.session_state:
    st.session_state.lang = "es"
t = I18N[st.session_state.lang]

# --- CSS: red->blue + ALL buttons blue
st.markdown("""
<style>
.hdr { padding:18px 20px; border-radius:20px;
  background: linear-gradient(90deg, rgba(190,0,0,0.16), rgba(0,80,200,0.16));
  border:1px solid rgba(0,0,0,0.08); }
.h1 { font-size:30px; font-weight:900; margin:0; line-height:1.1; text-align:center; }
.sub { font-size:13px; opacity:0.75; margin-top:8px; text-align:center; }

.card { padding:14px; border-radius:18px; border:1px solid rgba(0,0,0,0.08); background: rgba(255,255,255,0.78); }
.small { font-size:12px; opacity:0.75; }

/* Streamlit standard buttons */
div.stButton > button {
  width: 100%;
  height: 44px;
  border-radius: 14px;
  background: rgba(0,80,200,0.92) !important;
  color: white !important;
  border: 1px solid rgba(0,0,0,0.10) !important;
}
div.stButton > button:hover {
  background: rgba(0,80,200,1.0) !important;
  color: white !important;
}

/* Popover triggers are buttons too; ensure same style */
div[data-testid="stPopover"] button {
  background: rgba(0,80,200,0.92) !important;
  color: white !important;
  border-radius: 14px !important;
  height: 44px !important;
  border: 1px solid rgba(0,0,0,0.10) !important;
}
div[data-testid="stPopover"] button:hover {
  background: rgba(0,80,200,1.0) !important;
  color: white !important;
}
</style>
""", unsafe_allow_html=True)

# Header
st.markdown(f"""<div class="hdr"><div class="h1">{t["title"]}</div><div class="sub">{t["author"]}</div></div>""", unsafe_allow_html=True)

# Top row buttons
b1, b2, b3, b4 = st.columns([1.2, 1.2, 1.2, 1.2])

with b1:
    if st.button(t["clear"], use_container_width=True):
        keep = {"lang": st.session_state.lang}
        st.session_state.clear()
        st.session_state.update(keep)
        st.rerun()

with b2:
    with st.popover(t["upload"], use_container_width=True):
        up = st.file_uploader("JSON", type=["json"], label_visibility="collapsed")
        if up is not None:
            try:
                st.session_state["uploaded"] = json.load(up)
                st.success("OK")
            except Exception:
                st.error("JSON inválido")

with b3:
    with st.popover(t["refs"], use_container_width=True):
        st.markdown("""
### Autólogo
- **CD34 basales (absoluto)** = (%CD34 SP × GB del día) / 100  
- **Plerixafor**: <10 mandatorio; 10–20 individualizado con score; >20 no  
- **CD34/kg final**: <1 no; 1–<2 considerar nueva colecta; ≥2 apto (MM: OK Melphalan)

### Alogénico
- Fuente: **sangre periférica** o **médula ósea**
- Fórmulas en **mL**; GB bolsa en **miles** (200 = 200.000)
- Salidas: **CD34/TNC** ×10⁶/kg ; **CD3** ×10⁸/kg (principalmente si es sangre periférica)
- Proyección CD34/kg: lineal y conservadora (−20%)

### Inmunosupresión
- **Tacrolimus**: decisiones con niveles **cada 72 h** tras cambios (no antes)
        """)

with b4:
    # language toggle as a button (so it's blue too)
    if st.button(t["lang_btn"], use_container_width=True):
        st.session_state.lang = "en" if st.session_state.lang == "es" else "es"
        st.rerun()

tab_auto, tab_alo, tab_tdm, tab_imm = st.tabs([t["tab_auto"], t["tab_alo"], "Seguimiento (TDM)", t["tab_immuno"]])

# ================== AUTÓLOGO

with tab_auto:
    left, right = st.columns([1.05, 1.2])

    with left:
        st.markdown(f'<div class="card"><b>{t["auto_basales_title"]}</b></div>', unsafe_allow_html=True)
        st.write("")

        weight = st.number_input("Peso (kg)", key="imm_weight", min_value=1.0, value=80.0, step=1.0)
        pb_cd34p = st.number_input("% CD34 (sangre periférica)", min_value=0.0, value=0.1, step=0.01)
        pb_wbc = st.number_input("GB hemograma del día (ej. 30000)", min_value=0.0, value=30000.0, step=1000.0)
        if 0 < pb_wbc < 500:
            st.warning(t["wbc_warning"])

        cd34_abs = cd34_basales_abs(pb_cd34p, pb_wbc)

        st.markdown("---")
        st.markdown(f'<div class="card"><b>{t["collect_start"]}</b><div class="small">Datos del inicio para estimar y proyectar.</div></div>', unsafe_allow_html=True)
        st.write("")
        vol_ml_i = st.number_input("Volumen procesado (inicio) (mL)", min_value=0.0, value=50.0, step=10.0)
        v0 = st.number_input("Volemias (inicio) (dato de máquina)", min_value=0.0, value=0.7, step=0.1)
        ml_por_volemia = (vol_ml_i / v0) if v0 > 0 else 0.0
        st.caption(f"mL por 1 volemia (calculado): {ml_por_volemia:.1f} mL/volemia")

        bag_cd34p_i = st.number_input("% CD34 bolsa (inicio)", min_value=0.0, value=1.0, step=0.1)
        bag_gb_i = st.number_input("GB bolsa (inicio, miles)", min_value=0.0, value=200.0, step=1.0)
        if bag_gb_i > 5000:
            st.warning(t["gb_warning"])

        st.markdown("---")
        st.markdown(f'<div class="card"><b>{t["collect_end"]}</b><div class="small">Datos del final para el resultado real.</div></div>', unsafe_allow_html=True)
        st.write("")
        vol_ml_f = st.number_input("Volumen procesado (final) (mL)", min_value=0.0, value=300.0, step=10.0)
        vfinal = st.number_input("Volemias (final) (dato de máquina)", min_value=0.0, value=4.0, step=0.5)

        final_diff = st.checkbox(t["final_diff"], value=False)
        if final_diff:
            bag_cd34p_f = st.number_input("% CD34 bolsa (final)", min_value=0.0, value=bag_cd34p_i, step=0.1)
            bag_gb_f = st.number_input("GB bolsa (final, miles)", min_value=0.0, value=bag_gb_i, step=1.0)
        else:
            bag_cd34p_f = bag_cd34p_i
            bag_gb_f = bag_gb_i
            st.info("Final = Inicio (bloqueado). Activá “Final distinto” si cambia el laboratorio.")

        if bag_gb_f > 5000:
            st.warning(t["gb_warning"])

        indication = st.selectbox(t["indication"], ["mm","nhl","hl"],
                                 format_func=lambda x: {"mm":t["mm"],"nhl":t["nhl"],"hl":t["hl"]}[x])

    with right:
        st.markdown('<div class="card">', unsafe_allow_html=True)
        st.markdown("### Resultados")

        st.metric("CD34 basales (absoluto)", f"{cd34_abs:.1f}")

        plerix_text = ""
        score = None
        fr_selected = []

        if cd34_abs < 10:
            st.error(t["auto_rule_low"])
            plerix_text = t["auto_rule_low"]
        elif 10 <= cd34_abs <= 20:
            st.warning(t["auto_rule_mid"])
            plerix_text = t["auto_rule_mid"]

            st.markdown(f"#### {t['fr_title']}")
            fr_options = [
                "Edad ≥ 65 años",
                "Plaquetas basales bajas",
                "≥ 3 líneas previas de tratamiento",
                "Radioterapia previa con compromiso medular",
                "Exposición previa a lenalidomida",
                "Exposición previa a fludarabina / purine analogs",
                "Diagnóstico de linfoma",
                "Compromiso medular documentado",
                "Exposición previa a anti-CD38 (daratumumab/isatuximab)",
            ]
            fr_selected = st.multiselect("FR", fr_options, default=[])
            score = len(fr_selected)
            st.metric(t["score"], str(score))

            if score <= 1:
                st.success(t["score_01"])
            elif score == 2:
                st.warning(t["score_2"])
            else:
                st.error(t["score_3"])
        else:
            st.success(t["auto_rule_high"])
            plerix_text = t["auto_rule_high"]

        st.markdown("---")

        cd34kg0 = cd34kg_from_volemias(bag_cd34p_i, bag_gb_i, vol_ml_i, weight)
        st.metric("CD34/kg estimado (inicio) (×10⁶/kg)", f"{cd34kg0:.2f}")

        st.markdown(f"#### {t['projection']}")
        target_ml_4 = ml_por_volemia * 4.0
        target_ml_6 = ml_por_volemia * 6.0
        p4_lin = cd34kg0 * (target_ml_4 / vol_ml_i) if vol_ml_i > 0 else 0.0
        p4_cons = p4_lin * 0.80
        p6_lin = cd34kg0 * (target_ml_6 / vol_ml_i) if vol_ml_i > 0 else 0.0
        p6_cons = p6_lin * 0.80

        # Equivalentes en mL usando ml_por_volemia (solo informativo)
        if ml_por_volemia > 0:
            st.caption(f"Equivalente aproximado: 4 volemias ≈ {ml_por_volemia*4:.0f} mL | 6 volemias ≈ {ml_por_volemia*6:.0f} mL")

        cA, cB = st.columns(2)
        with cA:
            st.write("**4 volemias**")
            st.write(f"- {t['linear']}: {p4_lin:.2f}")
            st.write(f"- {t['cons']}: {p4_cons:.2f}")
        with cB:
            st.write("**6 volemias**")
            st.write(f"- {t['linear']}: {p6_lin:.2f}")
            st.write(f"- {t['cons']}: {p6_cons:.2f}")

        st.markdown("---")

        cd34kg_final = cd34kg_from_volemias(bag_cd34p_f, bag_gb_f, vol_ml_f, weight)
        st.metric("CD34/kg FINAL (×10⁶/kg)", f"{cd34kg_final:.2f}")
        st.caption(t["target"])

        st.markdown(f"#### {t['final_decision']}")
        dec = decision_by_final_cd34(cd34kg_final, indication)
        if dec == "no":
            st.error(t["final_no"]); final_msg = t["final_no"]
        elif dec == "warn":
            st.warning(t["final_warn"]); final_msg = t["final_warn"]
        elif dec == "ok_mm":
            st.success(t["final_ok_mm"]); final_msg = t["final_ok_mm"]
        else:
            st.success(t["final_ok_lym"]); final_msg = t["final_ok_lym"]

        ind_txt = {"mm": t["mm"], "nhl": t["nhl"], "hl": t["hl"]}[indication]
        lines = [
            f"{t['author']}",
            "",
            "AUTÓLOGO",
            f"Peso (kg): {weight}",
            f"CD34 basales absoluto: {cd34_abs:.1f}",
            f"Decisión plerixafor: {plerix_text}",
        ]
        if score is not None:
            lines += [
                f"Score mal movilizador: {score}",
                f"FR seleccionados: {', '.join(fr_selected) if fr_selected else '—'}",
            ]
        lines += [
            "",
            "COLECTA",
            f"Inicio: volumen={vol_ml_i} mL | volemias={v0} | %CD34 bolsa={bag_cd34p_i} | GB bolsa (miles)={bag_gb_i}",
            f"CD34/kg inicio (×10⁶/kg): {cd34kg0:.2f}",
            f"Proyección 4: lineal={p4_lin:.2f} | -20%={p4_cons:.2f}",
            f"Proyección 6: lineal={p6_lin:.2f} | -20%={p6_cons:.2f}",
            f"Final: volumen={vol_ml_f} mL | volemias={vfinal} | %CD34 bolsa={bag_cd34p_f} | GB bolsa (miles)={bag_gb_f}",
            f"CD34/kg final (×10⁶/kg): {cd34kg_final:.2f}",
            "",
            f"Indicación: {ind_txt}",
            f"Conclusión: {final_msg}",
        ]
        summary_text = "\n".join(lines)

        with st.expander(t["summary_title"], expanded=False):
            st.code(summary_text)

        st.download_button(
            t["download_summary"],
            data=summary_text.encode("utf-8"),
            file_name="resumen_trasplante_autologo.txt",
            mime="text/plain",
            use_container_width=True,
        )

        st.markdown("</div>", unsafe_allow_html=True)

# ================== ALOGÉNICO
with tab_alo:
    left, right = st.columns([1.05, 1.2])

    with left:
        st.markdown('<div class="card"><b>Alogénico</b></div>', unsafe_allow_html=True)
        st.write("")

        source = st.selectbox(t["source"], ["pb", "bm"], format_func=lambda x: t["src_pb"] if x=="pb" else t["src_bm"])
        w = st.number_input("Peso paciente (kg)", min_value=1.0, value=80.0, step=1.0, key="alo_w")

        st.markdown("**Inicio de colecta (para estimar/cortar)**")
        v_i_ml = st.number_input("Volemia inicial (mL)", min_value=0.0, value=50.0, step=1.0)
        gb_i = st.number_input("GB bolsa inicial (miles)", min_value=0.0, value=200.0, step=1.0)
        cd34p_i = st.number_input("% CD34 (inicio)", min_value=0.0, value=1.0, step=0.1)

        st.markdown("**Fin de colecta (resultado real)**")
        v_f_ml = st.number_input("Volemia final (mL)", min_value=0.0, value=150.0, step=1.0)
        gb_f = st.number_input("GB bolsa final (miles)", min_value=0.0, value=180.0, step=1.0)
        cd34p_f = st.number_input("% CD34 (final)", min_value=0.0, value=cd34p_i, step=0.1)

        # CD3 only if PB source
        if source == "pb":
            cd3p = st.number_input("% CD3", key="imm_cd3p", min_value=0.0, value=30.0, step=0.5)
        else:
            cd3p = 0.0

        if gb_i > 5000 or gb_f > 5000:
            st.warning(t["gb_warning"])

    with right:
        st.markdown('<div class="card">', unsafe_allow_html=True)
        st.markdown("### Resultados")

        cd34_i = cd34kg_ml(cd34p_i, v_i_ml, gb_i, w)
        cd34_f = cd34kg_ml(cd34p_f, v_f_ml, gb_f, w)
        tnc_f = tnc_kg_final(v_f_ml, gb_f, w)

        if source == "pb":
            cd3_f = cd3kg_final(cd3p, v_f_ml, gb_f, w)
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("CD34/kg inicial (×10⁶/kg)", f"{cd34_i:.2f}")
            c2.metric("CD34/kg final (×10⁶/kg)", f"{cd34_f:.2f}")
            c3.metric("CD3/kg final (×10⁸/kg)", f"{cd3_f:.2f}")
            c4.metric("TNC/kg final (×10⁶/kg)", f"{tnc_f:.2f}")
        else:
            c1, c2, c3 = st.columns(3)
            c1.metric("CD34/kg inicial (×10⁶/kg)", f"{cd34_i:.2f}")
            c2.metric("CD34/kg final (×10⁶/kg)", f"{cd34_f:.2f}")
            c3.metric("TNC/kg final (×10⁶/kg)", f"{tnc_f:.2f}")

        st.markdown(f"#### {t['projection']}")
        proj_to_ml = st.number_input("Proyectar CD34/kg a (mL)", min_value=0.0, value=200.0, step=10.0)
        lin, cons = project_cd34kg_ml(cd34_i, v_i_ml, proj_to_ml, drop=0.20)
        if lin is not None:
            st.write(f"- {t['linear']}: {lin:.2f} ×10⁶/kg")
            st.write(f"- {t['cons']}: {cons:.2f} ×10⁶/kg")

        # Summary download
        src_txt = t["src_pb"] if source=="pb" else t["src_bm"]
        lines = [
            f"{t['author']}",
            "",
            "ALOGÉNICO",
            f"Fuente de CPH: {src_txt}",
            f"Peso paciente (kg): {w}",
            f"Inicio: mL={v_i_ml} | GB (miles)={gb_i} | %CD34={cd34p_i}",
            f"CD34/kg inicial (×10⁶/kg): {cd34_i:.2f}",
            f"Final: mL={v_f_ml} | GB (miles)={gb_f} | %CD34={cd34p_f}",
            f"CD34/kg final (×10⁶/kg): {cd34_f:.2f}",
            f"TNC/kg final (×10⁶/kg): {tnc_f:.2f}",
        ]
        if source=="pb":
            lines += [f"CD3/kg final (×10⁸/kg): {cd3_f:.2f}"]
        lines += [f"Proyección a {proj_to_ml} mL: lineal={lin:.2f} | -20%={cons:.2f}"]
        summary = "\n".join(lines)

        with st.expander(t["summary_title"], expanded=False):
            st.code(summary)

        st.download_button(
            "⬇️ Descargar resumen alo (.txt)",
            data=summary.encode("utf-8"),
            file_name="resumen_trasplante_alogenico.txt",
            mime="text/plain",
            use_container_width=True,
        )

        st.markdown("</div>", unsafe_allow_html=True)


# ================== SEGUIMIENTO TDM
init_db()
with tab_tdm:
    st.markdown('<div class="card">', unsafe_allow_html=True)
    st.markdown("### Seguimiento de inmunosupresores (por paciente)")

    left, right = st.columns([1.05, 1.0])

    with left:
        st.markdown("**Paciente**")
        mrn = st.text_input("ID / MRN", value="")
        name = st.text_input("Nombre (opcional)", value="")
        if st.button("➕ Crear / Guardar paciente", use_container_width=True):
            if mrn.strip():
                upsert_patient(mrn, name)
                st.success("Paciente guardado.")
            else:
                st.error("Cargá un ID/MRN.")

        st.markdown("---")
        pats = list_patients()
        if not pats:
            st.info("Todavía no hay pacientes.")
            patient_id = None
        else:
            options = [f'{p["mrn"]} — {p["name"]}'.strip(" —") for p in pats]
            sel = st.selectbox("Seleccionar paciente", options=options)
            patient_id = pats[options.index(sel)]["id"]

        if patient_id is not None:
            st.markdown("---")
            st.markdown("**Targets (se guardan por paciente)**")
            pat = get_patient(patient_id)

            # Defaults if empty
            csa_lo = float(pat.get("csa_lo") or TARGETS_DEFAULT["csa"][0])
            csa_hi = float(pat.get("csa_hi") or TARGETS_DEFAULT["csa"][1])
            tac_lo = float(pat.get("tacro_lo") or TARGETS_DEFAULT["tacro"][0])
            tac_hi = float(pat.get("tacro_hi") or TARGETS_DEFAULT["tacro"][1])
            sir_lo = float(pat.get("siro_lo") or TARGETS_DEFAULT["siro"][0])
            sir_hi = float(pat.get("siro_hi") or TARGETS_DEFAULT["siro"][1])

            c1, c2 = st.columns(2)
            with c1:
                csa_lo_in = st.number_input("CsA low", value=csa_lo, step=10.0)
                tac_lo_in = st.number_input("Tacro low", value=tac_lo, step=0.5)
                sir_lo_in = st.number_input("Siro low", value=sir_lo, step=0.5)
            with c2:
                csa_hi_in = st.number_input("CsA high", value=csa_hi, step=10.0)
                tac_hi_in = st.number_input("Tacro high", value=tac_hi, step=0.5)
                sir_hi_in = st.number_input("Siro high", value=sir_hi, step=0.5)

            if st.button("💾 Guardar targets", use_container_width=True):
                update_patient_targets(patient_id, csa_lo_in, csa_hi_in, tac_lo_in, tac_hi_in, sir_lo_in, sir_hi_in)
                st.success("Targets guardados.")

    with right:
        st.markdown("**Cargar dosaje**")
        if patient_id is None:
            st.info("Creá/seleccioná un paciente para cargar dosajes.")
        else:
            dt = st.text_input("Fecha/hora (AAAA-MM-DD HH:MM)", value=datetime.now().strftime("%Y-%m-%d %H:%M"))
            drug = st.selectbox("Droga", ["csa","tacro","siro"], key="imm_drug", format_func=lambda x: {"csa":"Ciclosporina","tacro":"Tacrolimus","siro":"Sirolimus"}[x])
            route = st.selectbox("Vía", ["ev","po","po_xl"], format_func=lambda x: {"ev":"EV continua","po":"VO (c/12)","po_xl":"VO XL"}[x])
            sample_type = st.selectbox("Tipo de muestra", ["trough","random","unknown"],
                                       format_func=lambda x: {"trough":"Valle / T0","random":"No valle (aleatoria)","unknown":"Desconocida"}[x])

            level = st.number_input("Nivel (ng/mL)", min_value=0.0, value=0.0, step=0.1)
            dose = st.number_input("Dosis total diaria (mg/día) — opcional", min_value=0.0, value=0.0, step=0.5)
            azole = st.selectbox("Azoles", ["none","fluco","vori","posa","isavu"],
                                 format_func=lambda x: {"none":"Sin azol","fluco":"Fluconazol","vori":"Voriconazol","posa":"Posaconazol","isavu":"Isavuconazol"}[x])
            creat = st.number_input("Creatinina (mg/dL) — opcional", min_value=0.0, value=0.0, step=0.1)

            st.markdown("**Eventos desde el último nivel**")
            ev_adj = st.checkbox("Ajuste de dosis hoy", value=False)
            ev_route = st.checkbox("Cambio de vía / formulación", value=False)
            ev_azole = st.checkbox("Cambio de azol (inicio/suspensión/cambio)", value=False)
            ev_renal = st.checkbox("Empeoramiento renal clínicamente relevante", value=False)

            note = st.text_area("Nota / decisión", value="", height=80)

            if st.button("💾 Guardar dosaje", use_container_width=True):
                try:
                    dt_iso = datetime.strptime(dt.strip(), "%Y-%m-%d %H:%M").isoformat(sep=" ")
                except Exception:
                    st.error("Formato inválido. Usá: AAAA-MM-DD HH:MM")
                    dt_iso = None

                if dt_iso and level > 0:
                    add_level(
                        patient_id=patient_id,
                        dt=dt_iso,
                        drug=drug,
                        route=route,
                        sample_type=sample_type,
                        level=float(level),
                        dose_mg_day=float(dose) if dose else None,
                        azole=azole,
                        creat=float(creat) if creat else None,
                        event_adjust=1 if ev_adj else 0,
                        event_route=1 if ev_route else 0,
                        event_azole=1 if ev_azole else 0,
                        event_renal=1 if ev_renal else 0,
                        note=note.strip() if note else None
                    )
                    st.success("Dosaje guardado.")

    st.markdown("---")

    if patient_id is not None:
        pat = get_patient(patient_id)
        targets = {
            "csa": (float(pat.get("csa_lo") or TARGETS_DEFAULT["csa"][0]), float(pat.get("csa_hi") or TARGETS_DEFAULT["csa"][1])),
            "tacro": (float(pat.get("tacro_lo") or TARGETS_DEFAULT["tacro"][0]), float(pat.get("tacro_hi") or TARGETS_DEFAULT["tacro"][1])),
            "siro": (float(pat.get("siro_lo") or TARGETS_DEFAULT["siro"][0]), float(pat.get("siro_hi") or TARGETS_DEFAULT["siro"][1])),
        }

        rows = get_levels(patient_id, drug="all")
        if not rows:
            st.info("Todavía no hay dosajes para este paciente.")
        else:
            df = pd.DataFrame(rows)
            df["dt"] = pd.to_datetime(df["dt"])
            df = df.sort_values("dt")

            non_trough = df[df["sample_type"].isin(["random","unknown"])]
            if not non_trough.empty:
                st.warning("⚠️ Hay dosajes no valle / desconocidos: interpretación limitada para decisiones de ajuste.")

            st.markdown("**Tabla (editable/borrable)**")
            st.dataframe(df, use_container_width=True, hide_index=True)

            # Edit/Delete
            st.markdown("**Editar / Borrar un registro**")
            opt = df.apply(lambda r: f'#{int(r["id"])} | {r["dt"].strftime("%Y-%m-%d %H:%M")} | {r["drug"]} | {r["level"]}', axis=1).tolist()
            sel = st.selectbox("Elegir registro", opt)
            level_id = int(sel.split("|")[0].replace("#","").strip())
            row = df[df["id"]==level_id].iloc[0]

            e1, e2 = st.columns(2)
            with e1:
                new_level = st.number_input("Nivel (nuevo)", value=float(row["level"]), step=0.1)
                new_note = st.text_input("Nota (nueva)", value=str(row.get("note") or ""))
                if st.button("✏️ Guardar edición", use_container_width=True):
                    update_level(level_id, level=float(new_level), note=new_note.strip())
                    st.success("Registro actualizado.")
                    st.rerun()
            with e2:
                if st.button("🗑️ Borrar registro", use_container_width=True):
                    delete_level(level_id)
                    st.success("Registro borrado.")
                    st.rerun()

            st.markdown("---")
            st.markdown("**Gráfico (con eventos + banda de target del paciente)**")

            df["drug_label"] = df["drug"].map({"csa":"CsA","tacro":"Tacro","siro":"Siro"})
            df["lo"] = df["drug"].map(lambda d: targets[d][0])
            df["hi"] = df["drug"].map(lambda d: targets[d][1])

            # Event markers
            ev_df = df.copy()
            ev_df["has_event"] = (ev_df["event_adjust"]==1) | (ev_df["event_route"]==1) | (ev_df["event_azole"]==1) | (ev_df["event_renal"]==1)
            ev_df = ev_df[ev_df["has_event"]]

            base = alt.Chart(df).encode(x=alt.X("dt:T", title="Fecha"))
            band = base.mark_area(opacity=0.15).encode(y=alt.Y("lo:Q", title="Nivel"), y2="hi:Q")

            line = base.mark_line().encode(
                y="level:Q",
                tooltip=["dt:T","drug_label:N","route:N","sample_type:N","level:Q","azole:N","creat:Q","note:N"]
            )
            pts = base.mark_point(filled=True, size=80).encode(
                y="level:Q",
                tooltip=["dt:T","drug_label:N","route:N","sample_type:N","level:Q","azole:N","creat:Q","note:N"]
            )

            # vertical rules for events
            if not ev_df.empty:
                rules = alt.Chart(ev_df).mark_rule(opacity=0.35).encode(x="dt:T")
                chart = (band + line + pts + rules).facet(row=alt.Row("drug_label:N", title=None)).resolve_scale(y="independent")
            else:
                chart = (band + line + pts).facet(row=alt.Row("drug_label:N", title=None)).resolve_scale(y="independent")

            st.altair_chart(chart, use_container_width=True)

            st.markdown("**TTR (Rosendaal) — usando targets del paciente**")
            ttr_lines = []
            for d in ["csa","tacro","siro"]:
                sdf = df[df["drug"] == d].copy()
                if len(sdf) < 2:
                    continue
                lo, hi = targets[d]
                times = list(sdf["dt"].dt.to_pydatetime())
                levels = list(sdf["level"].astype(float))
                ttr = rosendaal_ttr(times, levels, lo, hi)
                st.write(f"- **{d.upper()}** | En rango: **{ttr['in']:.1f}%** | Bajo: {ttr['low']:.1f}% | Alto: {ttr['high']:.1f}%")
                ttr_lines.append((d, ttr))

            st.markdown("**Próximo dosaje recomendado (según última medición por droga)**")
            recs = []
            for d in ["csa","tacro","siro"]:
                sdf = df[df["drug"]==d].copy()
                if sdf.empty:
                    continue
                last = sdf.iloc[-1]
                status = in_range(d, float(last["level"]), targets=targets)
                due, why = next_due(
                    d,
                    str(last["route"]),
                    status,
                    bool(int(last["event_adjust"])),
                    bool(int(last["event_route"])),
                    bool(int(last["event_azole"])),
                    bool(int(last["event_renal"])),
                    last["dt"].to_pydatetime()
                )
                st.write(f"- **{d.upper()}** | último: {last['level']:.2f} ({status}) → **próximo**: {due.strftime('%Y-%m-%d %H:%M')} — {why}")
                recs.append((d, last, status, due, why))

            # Summary (copy + download)
            pat_label = f'{pat.get("mrn","")} — {pat.get("name","")}'.strip(" —")
            summary = []
            summary.append("Dr. Matías Carreras")
            summary.append("")
            summary.append(f"SEGUIMIENTO TDM — {pat_label}")
            summary.append("")
            summary.append("TARGETS:")
            summary.append(f"CsA: {targets['csa'][0]}–{targets['csa'][1]} | Tacro: {targets['tacro'][0]}–{targets['tacro'][1]} | Siro: {targets['siro'][0]}–{targets['siro'][1]}")
            summary.append("")
            if ttr_lines:
                summary.append("TTR (Rosendaal):")
                for d, ttr in ttr_lines:
                    summary.append(f"- {d.upper()}: En rango {ttr['in']:.1f}% | Bajo {ttr['low']:.1f}% | Alto {ttr['high']:.1f}%")
                summary.append("")
            summary.append("PRÓXIMOS DOSAJES SUGERIDOS:")
            for d, last, status, due, why in recs:
                summary.append(f"- {d.upper()}: último {float(last['level']):.2f} ({status}) → {due.strftime('%Y-%m-%d %H:%M')} | {why}")

            summary_text = "\n".join(summary)

            with st.expander("Resumen clínico (copiable)", expanded=False):
                st.code(summary_text)

            st.download_button(
                "⬇️ Descargar resumen seguimiento (.txt)",
                data=summary_text.encode("utf-8"),
                file_name="seguimiento_tdm.txt",
                mime="text/plain",
                use_container_width=True,
            )

    st.markdown("</div>", unsafe_allow_html=True)

# ================== INMUNOSUPRESIÓN
# ================== INMUNOSUPRESIÓN
# ================== INMUNOSUPRESIÓN
with tab_imm:
    st.markdown('<div class="card"><b>Dosis de inicio (calculadora)</b></div>', unsafe_allow_html=True)

    init_c1, init_c2, init_c3 = st.columns(3)

    with init_c1:
        init_weight = st.number_input("Peso para dosis de inicio (kg)", min_value=1.0, value=80.0, step=1.0, key="imm_init_weight")

    with init_c2:
        init_drug = st.selectbox(
            "Droga (inicio)",
            ["csa", "tacro", "siro"],
            key="imm_init_drug",
            format_func=lambda x: {"csa":"Ciclosporina", "tacro":"Tacrolimus", "siro":"Sirolimus"}[x],
        )

    with init_c3:
        if init_drug == "csa":
            init_route = st.selectbox("Vía (inicio)", ["iv","po"], key="imm_init_route_csa",
                                      format_func=lambda x: "EV continua" if x=="iv" else "VO (jarabe) c/12h")
        elif init_drug == "tacro":
            init_route = st.selectbox("Vía (inicio)", ["iv","po","xl"], key="imm_init_route_tacro",
                                      format_func=lambda x: {"iv":"EV continua","po":"VO c/12h","xl":"VO XL (1/día)"}[x])
        else:
            init_route = "po"
            st.write("Vía (inicio): VO 1/día")

    # Cálculo dosis inicio según tus reglas
    init_txt = ""
    init_dose_mg_day = None

    if init_drug == "csa":
        if init_route == "iv":
            init_dose_mg_day = 2.0 * init_weight  # 2 mg/kg/día EV
            # ampollas 50 mg
            vials = init_dose_mg_day / 50.0
            init_txt = f"CsA EV inicio: {init_dose_mg_day:.0f} mg/día (≈ {vials:.1f} ampollas de 50 mg/día)"
        else:
            # Si partís directo VO: dejamos equivalente práctico (muchos arrancan EV y pasan a VO x2)
            # Si querés VO directo: lo dejo como 4 mg/kg/día (equivalente a EV*2)
            init_dose_mg_day = 4.0 * init_weight
            per12 = init_dose_mg_day / 2.0
            # jarabe: múltiplos 25 mg por toma
            per12 = round(per12 / 25.0) * 25.0
            init_dose_mg_day = per12 * 2.0
            init_txt = f"CsA VO inicio: {per12:.0f} mg c/12h (total {init_dose_mg_day:.0f} mg/día)"

    elif init_drug == "tacro":
        if init_route == "iv":
            init_dose_mg_day = 0.03 * init_weight  # 0,03 mg/kg/día EV
            init_txt = f"Tacro EV inicio: {init_dose_mg_day:.2f} mg/día (infusión continua)"
        elif init_route == "xl":
            # VO = EV x3
            init_dose_mg_day = (0.03 * init_weight) * 3.0
            # redondeo a 0.5 mg
            init_dose_mg_day = round(init_dose_mg_day / 0.5) * 0.5
            init_txt = f"Tacro VO XL inicio: {init_dose_mg_day:.1f} mg 1 vez/día"
        else:
            init_dose_mg_day = (0.03 * init_weight) * 3.0
            per12 = init_dose_mg_day / 2.0
            per12 = round(per12 / 0.5) * 0.5
            init_dose_mg_day = per12 * 2.0
            init_txt = f"Tacro VO inicio: {per12:.1f} mg c/12h (total {init_dose_mg_day:.1f} mg/día)"

    else:  # siro
        # VO 2–4 mg/día (lo hacemos seleccionable)
        siro_init = st.selectbox("Sirolimus inicio", [2.0, 3.0, 4.0], key="imm_init_siro_mg",
                                 format_func=lambda x: f"{x:.0f} mg/día")
        init_dose_mg_day = siro_init
        init_txt = f"Sirolimus VO inicio: {init_dose_mg_day:.0f} mg/día"

    st.info(init_txt)

    # Botón para copiar a "dosis actual"
    # (esto carga el valor en el widget del motor si usás key='imm_dose')
    if st.button("➡️ Usar esta dosis como 'Dosis actual' del motor", key="imm_copy_init", use_container_width=True):
        st.session_state["imm_dose"] = float(init_dose_mg_day or 0.0)
        st.success("Dosis copiada a 'Dosis actual'.")

    st.markdown('<div class="card"><b>Inmunosupresión — Motor de ajuste</b></div>', unsafe_allow_html=True)
    st.write("")

    c1, c2, c3 = st.columns(3)
    with c1:
        drug = st.selectbox(
            "Droga",
            ["csa", "tacro", "siro"],
            format_func=lambda x: {"csa": "Ciclosporina", "tacro": "Tacrolimus", "siro": "Sirolimus"}[x],
        )
    with c2:
        weight = st.number_input("Peso (kg)", min_value=1.0, value=80.0, step=1.0)
    with c3:
        creat = st.number_input("Creatinina (mg/dL)", key="imm_creat", min_value=0.1, value=1.0, step=0.1)

    c4, c5, c6 = st.columns(3)
    with c4:
        azole = st.selectbox("Azol", ["none", "fluco", "vori", "posa", "isavu"], key="imm_azole",
            format_func=lambda x: {
                "none": "Sin azoles",
                "fluco": "Fluconazol",
                "vori": "Voriconazol",
                "posa": "Posaconazol",
                "isavu": "Isavuconazol",
            }[x],
        )
    with c5:
        if drug == "csa":
            route = st.selectbox("Vía", ["iv","po"], key="imm_route_csa", format_func=lambda x: "EV continua" if x == "iv" else "VO (jarabe) c/12h")
        elif drug == "tacro":
            route = st.selectbox("Vía", ["iv","po","xl"], key="imm_route_tacro", format_func=lambda x: {"iv": "EV continua", "po": "VO c/12h", "xl": "VO XL (1/día)"}[x])
        else:
            route = "po"
            st.write("Vía: VO (1/día)")
    with c6:
        level = st.number_input("Nivel actual (ng/mL)", key="imm_level", min_value=0.0, value=0.0, step=0.1)

    st.markdown("---")

    d1, d2 = st.columns(2)
    with d1:
        current_dose = st.number_input("Dosis actual (mg/día)", key="imm_dose", min_value=0.0, value=0.0, step=1.0)
    with d2:
        st.caption("CsA VO jarabe: redondeo en múltiplos de 25 mg por toma. CsA EV: ampollas de 50 mg.")

    run = st.button("🧠 Calcular ajuste sugerido", use_container_width=True)

    if run:
        res = recommend(
            drug=drug,
            current_dose_mg_day=current_dose,
            level=level,
            route=route,
            weight_kg=weight,
            azole=azole,
            creat=creat,
            consider_change=True,
        )

        st.markdown("### Resultado")
        st.info(f"**Target:** {res.target} ng/mL")

        if res.status == "in_range":
            st.success("En rango")
        elif res.status == "low":
            st.warning("Subterapéutico")
        elif res.status == "high":
            st.warning("Supraterapéutico")
        else:
            st.error("Conducta tipo HOLD / intervención")

        st.write(f"**Ajuste por nivel:** {res.level_action}")
        st.write(f"**Interacción (azol):** {res.azole_action}")
        st.write(f"**Combinación:** {res.combined_action}")

        st.markdown("#### Dosis sugerida")
        st.write(res.new_dose_display)

        st.markdown("#### Próximo dosaje recomendado")
        st.write(res.next_level_when)

        hc = (
            f"IS: {drug.upper()} | vía={route} | dosis actual={current_dose} mg/día | "
            f"nivel={level} (target {res.target}) | azol={azole} | creat={creat}. "
            f"Sugerencia: {res.new_dose_display}. Próximo nivel: {res.next_level_when}."
        )
        st.download_button(
            "⬇️ Descargar resumen IS (.txt)",
            data=hc.encode("utf-8"),
            file_name="resumen_inmunosupresion.txt",
            mime="text/plain",
            use_container_width=True,
        )
        st.code(hc)

        # === Guardar evento + historial del paciente
        st.markdown("### Seguimiento del paciente")

        save_evt = st.button("💾 Guardar evento", key="imm_save_evt", use_container_width=True)
        if save_evt:
            if not st.session_state.get("imm_pt_id"):
                st.error("Falta ID paciente.")
            else:
                row = {
                    "ts": now_iso(),
                    "patient_id": st.session_state.get("imm_pt_id",""),
                    "patient_name": st.session_state.get("imm_pt_name",""),
                    "drug": drug,
                    "route": route,
                    "azole": azole,
                    "creat": float(creat),
                    "level": float(level),
                    "dose_current_mg_day": float(current_dose),
                    "dose_suggested_text": res.new_dose_display,
                    "target": str(res.target),
                    "next_level_when": res.next_level_when,
                    "note": hc,
                }
                append_event(row)
                st.success("Evento guardado.")

        if st.session_state.get("imm_pt_id"):
            ev = load_patient_events(st.session_state["imm_pt_id"])
            if not ev:
                st.info("Sin eventos guardados para este paciente.")
            else:
                st.dataframe(ev, use_container_width=True)
        else:
            st.info("Ingresá ID paciente para ver historial.")

    st.markdown("---")
    st.caption("Nota: el motor sugiere ajustes por reglas predefinidas. La decisión final es clínica.")

    st.markdown('<div class="card">', unsafe_allow_html=True)
