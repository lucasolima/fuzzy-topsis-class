import streamlit as st
import html
import unicodedata
from src.core.data_repository import system_data
from src.services.ftopsis_service import FTopsisService


PRIORITY_COLORS = {
    "alta": "#d9ead3",
    "media": "#fff2cc",
    "baixa": "#f4cccc",
}


def _priority_style(label):
    normalized = unicodedata.normalize("NFKD", str(label).lower())
    normalized = "".join(char for char in normalized if not unicodedata.combining(char))
    for priority, color in PRIORITY_COLORS.items():
        if priority in normalized:
            return f"background-color: {color}; color: #333;"
    return ""


def _alternative_registration_order(alt_id):
    suffix = str(alt_id).removeprefix("ALT")
    return (0, int(suffix)) if suffix.isdigit() else (1, str(alt_id))


# Helper function to display and clear messages from session state
def _display_and_clear_messages():
    if "messages" in st.session_state and st.session_state.messages:
        for msg_type, msg_text in st.session_state.messages:
            if msg_type == "success":
                st.success(msg_text)
            elif msg_type == "error":
                st.error(msg_text)
            elif msg_type == "warning":
                st.warning(msg_text)
            elif msg_type == "info":
                st.info(msg_text)
        st.session_state.messages = [] # Clear messages after displaying


def _render_html_table(headers, rows):
    header_html = "".join(f"<th>{html.escape(str(header))}</th>" for header in headers)
    body_html = ""
    for row in rows:
        cells = []
        for cell in row:
            value = cell.get("value", "")
            style = cell.get("style", "")
            cells.append(f'<td style="{style}">{html.escape(str(value))}</td>')
        body_html += f"<tr>{''.join(cells)}</tr>"

    table_html = f"""
    <style>
        .ftopsis-table {{
            width: max-content;
            max-width: 100%;
            border-collapse: collapse;
        }}
        .ftopsis-table th, .ftopsis-table td {{
            border: 1px solid #ddd;
            padding: 0.5rem;
            text-align: left;
        }}
        .ftopsis-table th {{
            background: #f5f5f5;
            font-weight: 600;
        }}
    </style>
    <table class="ftopsis-table">
        <thead><tr>{header_html}</tr></thead>
        <tbody>{body_html}</tbody>
    </table>
    """
    st.markdown(table_html, unsafe_allow_html=True)


@st.cache_data(show_spinner=False)
def _calculate_classification(
    alternatives,
    criteria,
    evaluations,
    fuzzy_alternatives,
    criteria_weights,
    fuzzy_weights,
    classes,
):
    ftopsis_service = FTopsisService(
        criteria=criteria,
        alternatives=alternatives,
        evaluations=evaluations,
        fuzzy_alternatives=fuzzy_alternatives,
        criteria_weights=criteria_weights,
        fuzzy_weights=fuzzy_weights,
        classes=classes,
    )

    raw_matrix = ftopsis_service.build_decision_matrix()
    raw_matrix_classes = ftopsis_service.build_classes_matrix()
    ideal_values = ftopsis_service.get_global_ideal_values(raw_matrix, raw_matrix_classes)
    normalized_matrix, _ = ftopsis_service.normalize_matrix(raw_matrix, ideal_values)
    normalized_matrix_classes, _ = ftopsis_service.normalize_matrix(raw_matrix_classes, ideal_values)
    weighted_matrix = ftopsis_service.weight_matrix(normalized_matrix)
    weighted_matrix_classes = ftopsis_service.weight_matrix(normalized_matrix_classes)
    agrupamentos = ftopsis_service.calculate_ideal_solution_from_classes(weighted_matrix_classes)
    ideals_distances = ftopsis_service.calculate_distances_ideais(weighted_matrix, agrupamentos)

    if not ideals_distances:
        return [], []

    ideals_cci = ftopsis_service.calculate_cci_ideais(ideals_distances)
    label_order = list(next(iter(ideals_cci.values())).keys()) if ideals_cci else []
    cci_rows = []
    ordered_alt_ids = sorted(alternatives, key=_alternative_registration_order)
    display_codes = {alt_id: f"DC{index}" for index, alt_id in enumerate(ordered_alt_ids, start=1)}
    for alt_id in sorted(ideals_cci, key=_alternative_registration_order):
        info_cci = ideals_cci[alt_id]
        row = {
            "Alternativa": alternatives.get(alt_id, alt_id),
            "Código de exibição": display_codes.get(alt_id, alt_id),
        }

        best_class = None
        greater_cci = -1.0

        for label_combinacao in label_order:
            cci_val = info_cci.get(label_combinacao, 0.0)
            row[label_combinacao] = cci_val
            if cci_val > greater_cci:
                greater_cci = cci_val
                best_class = label_combinacao

        row["Classe Recomendada"] = best_class
        cci_rows.append(row)

    return cci_rows, label_order

def render_weighted_matrix():
    if "messages" not in st.session_state:
        st.session_state.messages = []
    _display_and_clear_messages()
    st.header("Classificação Final")
    st.markdown(
        "Classificação das demandas por perfil de prioridade. **O maior CCi indica a classe recomendada para cada demanda.**"
    )

    alternatives = system_data.get_alternatives()
    criteria = system_data.get_criteria()
    evaluations = system_data.get_evaluations()
    fuzzy_alternatives = system_data.get_fuzzy_number_alternatives()
    criteria_weights = system_data.get_criteria_weights()
    fuzzy_weights = system_data.get_fuzzy_number_weights()
    classes = system_data.get_classes()

    if not alternatives or not criteria:
        st.session_state.messages.append(("warning", "É necessário cadastrar demandas e critérios primeiro."))
        return

    if not evaluations:
        st.session_state.messages.append(("info", "Nenhuma avaliação foi preenchida ainda. Vá para a aba de Avaliações."))
        return
        
    if not criteria_weights:
        st.session_state.messages.append(("info", "Nenhum peso definido ainda. Vá para a aba de Pesos."))
        return

    cci_rows, label_order = _calculate_classification(
        alternatives,
        criteria,
        evaluations,
        fuzzy_alternatives,
        criteria_weights,
        fuzzy_weights,
        classes,
    )

    if cci_rows:
        headers = ["Alternativa"] + label_order + ["Classe Recomendada"]
        table_rows = []
        for row in cci_rows:
            max_cci = max((row[label] for label in label_order), default=0.0)
            formatted_row = []
            formatted_row.append({"value": row["Código de exibição"]})
            for label in label_order:
                value = row[label]
                style = _priority_style(label) if value == max_cci else ""
                formatted_row.append({"value": f"{value:.3f}", "style": style})
            formatted_row.append({
                "value": row["Classe Recomendada"],
                "style": _priority_style(row["Classe Recomendada"]),
            })
            table_rows.append(formatted_row)

        _render_html_table(headers, table_rows)

        st.markdown("---")
        st.header("Ranking Final")
        st.markdown("Lista das demandas avaliadas, ordenadas por **maior CCi** e **classe recomendada**.")

        # Dicionário de peso para ordenação das classes
        # Ex: "Alta Prioridade" -> 0, "Média Prioridade" -> 1, "Baixa Prioridade" -> 2
        classes_order = {c["description"]: i for i, c in enumerate(classes.values())}

        ranking_data = []
        for row in cci_rows:
            greater_cci = max((row[label] for label in label_order), default=0.0)
            classe_rec = row["Classe Recomendada"]
            ranking_data.append({
                "Alternativa": row["Alternativa"],
                "Pontuação": greater_cci,
                "Classe": classe_rec,
                "ordem_classe": classes_order.get(classe_rec, 99)
            })

        ranking_data.sort(key=lambda item: (item["ordem_classe"], -item["Pontuação"]))

        ranking_rows = [
            [
                {"value": item["Alternativa"], "style": _priority_style(item["Classe"])},
                {"value": f'{item["Pontuação"]:.3f}', "style": _priority_style(item["Classe"])},
                {"value": item["Classe"], "style": _priority_style(item["Classe"])},
            ]
            for item in ranking_data
        ]
        _render_html_table(["Alternativa", "Pontuação", "Classe"], ranking_rows)
