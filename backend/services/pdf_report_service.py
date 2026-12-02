"""
Server-Side Medical ECG Report PDF Generator (Phase 5C).

Uses ReportLab to render a structured, readable clinical report from persisted
database records while keeping AI decision-support outputs visually separated
from physician-authored clinical interpretations. Never reruns inference,
normalizes probabilities, or invents missing metadata.
"""

import io
from typing import Any, Dict, List, Optional
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

CLASS_DISPLAY_NAMES = {
    "NORM": "Normal ECG (NORM)",
    "MI": "Myocardial Infarction (MI)",
    "STTC": "ST/T-wave Change (STTC)",
    "CD": "Conduction Disturbance (CD)",
    "HYP": "Hypertrophy (HYP)",
}


def _esc(value: Optional[Any], fallback: str = "Not recorded") -> str:
    if value is None:
        return escape(fallback)
    text = str(value).strip()
    return escape(text) if text else escape(fallback)


def generate_medical_report_pdf(
    *,
    report_data: Dict[str, Any],
    patient_data: Dict[str, Any],
    study_data: Dict[str, Any],
    ai_summary: Optional[Dict[str, Any]],
) -> bytes:
    """Render a persisted MedicalReport and its linked records into PDF bytes."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=LETTER,
        leftMargin=0.65 * inch,
        rightMargin=0.65 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
        title=f"ECG Intelligence Medical Report - {report_data['id']}",
        author=str(report_data.get("finalized_by_doctor_name") or report_data.get("author_doctor_name") or "ECG Intelligence"),
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Heading1"],
        fontSize=16,
        leading=20,
        textColor=colors.HexColor("#0f172a"),
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "ReportSubtitle",
        parent=styles["Normal"],
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#475569"),
        spaceAfter=10,
    )
    section_style = ParagraphStyle(
        "SectionHeader",
        parent=styles["Heading2"],
        fontSize=11.5,
        leading=15,
        textColor=colors.HexColor("#1e293b"),
        spaceBefore=10,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "BodyTextClean",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13.5,
        textColor=colors.HexColor("#0f172a"),
        spaceAfter=6,
    )
    disclaimer_style = ParagraphStyle(
        "DisclaimerStyle",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=11.5,
        textColor=colors.HexColor("#92400e"),
        backColor=colors.HexColor("#fef3c7"),
        borderPadding=6,
        spaceAfter=8,
    )

    story: List[Any] = []

    # Title Banner
    story.append(Paragraph("ECG Intelligence — Clinical ECG Report", title_style))
    story.append(
        Paragraph(
            f"Report ID: <b>{_esc(report_data.get('id'))}</b> | "
            f"Status: <b>FINALIZED</b> | "
            f"Scope: <b>{_esc(report_data.get('report_scope'))}</b>",
            subtitle_style,
        )
    )
    story.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#cbd5e1")))
    story.append(Spacer(1, 8))

    # Section A: Metadata
    story.append(Paragraph("Section A: Report, Patient &amp; ECG Study Metadata", section_style))
    meta_rows = [
        ["Patient Name", _esc(patient_data.get("full_name")), "Patient Code", _esc(patient_data.get("patient_code"))],
        ["Date of Birth", _esc(patient_data.get("date_of_birth")), "Sex", _esc(patient_data.get("sex"))],
        ["Study Label", _esc(study_data.get("record_label")), "Source Format", _esc(str(study_data.get("source_format", "")).upper())],
        ["Original File", _esc(study_data.get("original_filename")), "Signal Spec", f"{study_data.get('sampling_rate_hz', 'N/A')} Hz / {study_data.get('num_samples', 'N/A')} samples"],
        ["Created (UTC)", _esc(report_data.get("created_at_utc")), "Finalized (UTC)", _esc(report_data.get("finalized_at_utc"))],
        ["Author Doctor", _esc(report_data.get("author_doctor_name")), "Reviewing Doctor", _esc(report_data.get("reviewed_by_doctor_name"))],
    ]
    meta_table = Table(meta_rows, colWidths=[1.2 * inch, 2.35 * inch, 1.2 * inch, 2.35 * inch])
    meta_table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f1f5f9")),
                ("BACKGROUND", (2, 0), (2, -1), colors.HexColor("#f1f5f9")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(meta_table)
    story.append(Spacer(1, 10))

    # Section B: AI Research / Decision-Support Output
    story.append(Paragraph("Section B: AI Research / Decision-Support Summary (Non-Diagnostic)", section_style))
    story.append(
        Paragraph(
            "<b>NOTICE:</b> Automated AI outputs below are research and clinical decision-support "
            "estimates only (independent calibrated multi-label sigmoid probabilities; not normalized "
            "to 100%). They do <b>not</b> constitute a confirmed clinical diagnosis.",
            disclaimer_style,
        )
    )

    if ai_summary:
        probs = ai_summary.get("probabilities") or {}
        story.append(
            Paragraph(
                f"Analysis ID: <b>{_esc(ai_summary.get('analysis_id'))}</b> | "
                f"Model: <b>{_esc(ai_summary.get('model_name'))}</b> ({_esc(ai_summary.get('model_version'))}) | "
                f"Temperature: <b>{_esc(ai_summary.get('temperature'))}</b> | "
                f"Highest Calibrated Class: <b>{_esc(ai_summary.get('predicted_class'))}</b>",
                body_style,
            )
        )

        prob_rows = [["Diagnostic Superclass", "Calibrated Probability (Exact Persisted)"]]
        for code in ("NORM", "MI", "STTC", "CD", "HYP"):
            val = probs.get(code)
            pct_str = f"{float(val) * 100:.2f}% ({float(val):.4f})" if val is not None else "Not recorded"
            prob_rows.append([CLASS_DISPLAY_NAMES.get(code, code), pct_str])

        prob_table = Table(prob_rows, colWidths=[3.8 * inch, 3.3 * inch])
        prob_table.setStyle(
            TableStyle(
                [
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                    ("PADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(prob_table)
        story.append(Spacer(1, 6))

        if ai_summary.get("has_explanation"):
            leads = ai_summary.get("top_activating_leads") or []
            lead_str = ", ".join(
                f"{item.get('lead', '?')} ({item.get('energy_score', '?')})" for item in leads
            ) or "Not recorded"
            story.append(
                Paragraph(
                    f"<b>Grad-CAM Temporal Attribution Summary:</b> Target Class: {_esc(ai_summary.get('explanation_target_class'))} | "
                    f"Peak Activation Time: {_esc(ai_summary.get('peak_activation_time_s'))}s | "
                    f"Top Activating Leads: {_esc(lead_str)}. "
                    "(Temporal attribution highlights model focus regions; it does not prove causality.)",
                    body_style,
                )
            )
        else:
            story.append(Paragraph("<b>Grad-CAM Temporal Attribution Summary:</b> No Grad-CAM explanation attached to this report.", body_style))
    else:
        story.append(Paragraph("No persisted AI analysis summary linked to this report.", body_style))

    story.append(Spacer(1, 8))
    story.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#1e40af")))

    # Section C: Doctor-Authored Clinical Interpretation
    story.append(Paragraph("Section C: Physician Clinical Interpretation (Doctor-Authored)", section_style))
    story.append(Paragraph(f"<b>Clinical Interpretation:</b><br/>{_esc(report_data.get('clinical_interpretation'))}", body_style))
    story.append(Paragraph(f"<b>Recommendations:</b><br/>{_esc(report_data.get('recommendations'))}", body_style))
    story.append(Paragraph(f"<b>Doctor Notes:</b><br/>{_esc(report_data.get('doctor_notes'))}", body_style))

    story.append(Spacer(1, 6))
    attestation_rows = [
        ["Review Attestation", "Confirmed by reviewing physician prior to finalization."],
        ["Reviewed By", f"{_esc(report_data.get('reviewed_by_doctor_name'))} ({_esc(report_data.get('reviewed_at_utc'))})"],
        ["Finalized By", f"{_esc(report_data.get('finalized_by_doctor_name'))} ({_esc(report_data.get('finalized_at_utc'))})"],
    ]
    att_table = Table(attestation_rows, colWidths=[1.8 * inch, 5.3 * inch])
    att_table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eff6ff")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#93c5fd")),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(att_table)

    doc.build(story)
    return buffer.getvalue()
